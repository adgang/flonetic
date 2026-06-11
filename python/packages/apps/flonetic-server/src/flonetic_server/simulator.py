import logging
from datetime import datetime, timezone
from typing import Any, Dict

logger = logging.getLogger("flonetic.simulator")

class FivetranSimulator:
    def __init__(self, tenant_id: str = "northstar", tenant_name: str = "Northstar Outfitters"):
        self.tenant_id = tenant_id
        self.tenant_name = tenant_name

        # E-commerce storefront connections state
        self.quickstart_models = {
            "shopify_us": "NOT_PROVISIONED",
            "shopify_eu": "NOT_PROVISIONED",
            "stripe_payments": "NOT_PROVISIONED"
        }
        
        self.connections = {
            "shopify_us": {
                "id": "shopify_us",
                "group_id": "grp_ecommerce_1",
                "service": "shopify",
                "schema": "shopify_us_raw",
                "sync_frequency": 360,
                "schedule_type": "auto",
                "paused": False,
                "status": {
                    "setup_state": "CONNECTED",
                    "sync_state": "SCHEDULED",
                    "update_state": "WARNING", # Schema Warning
                    "is_historical_sync": False,
                    "setup_tests": [
                        {
                            "name": "Shopify API Connection",
                            "status": "SUCCESS",
                            "message": "Connected successfully."
                        }
                    ]
                },
                "config": {
                    "shop": "shopify-us-store-api"
                },
                "created_at": "2025-12-01T10:00:00.000Z",
                "succeeded_at": "2026-06-11T02:00:00.000Z",
                "failed_at": None
            },
            "shopify_eu": {
                "id": "shopify_eu",
                "group_id": "grp_ecommerce_1",
                "service": "shopify",
                "schema": "shopify_eu_raw",
                "sync_frequency": 360,
                "schedule_type": "auto",
                "paused": True, # Paused due to setup failure
                "status": {
                    "setup_state": "FAILED",
                    "sync_state": "PAUSED",
                    "update_state": "FAILED",
                    "is_historical_sync": False,
                    "setup_tests": [
                        {
                            "name": "API Authentication",
                            "status": "FAILED",
                            "message": "Store Access Token has expired or been revoked. Reconnect needed."
                        }
                    ]
                },
                "config": {
                    "shop": "shopify-eu-store-api"
                },
                "created_at": "2026-01-10T14:30:00.000Z",
                "succeeded_at": "2026-06-10T10:00:00.000Z",
                "failed_at": "2026-06-11T01:00:00.000Z"
            },
            "stripe_payments": {
                "id": "stripe_payments",
                "group_id": "grp_ecommerce_1",
                "service": "stripe",
                "schema": "stripe_billing",
                "sync_frequency": 60,
                "schedule_type": "auto",
                "paused": False,
                "status": {
                    "setup_state": "CONNECTED",
                    "sync_state": "SCHEDULED",
                    "update_state": "SUCCESS",
                    "is_historical_sync": False,
                    "setup_tests": [
                        {
                            "name": "API Key Verification",
                            "status": "SUCCESS",
                            "message": "Key is valid."
                        }
                    ]
                },
                "config": {
                    "api_key": "sk_live_••••••••••••"
                },
                "created_at": "2026-02-20T14:00:00.000Z",
                "succeeded_at": "2026-06-11T02:15:00.000Z",
                "failed_at": None
            }
        }

        # Mock schema configs for Shopify US (demonstrates drift)
        self.schema_configs = {
            "shopify_us": {
                "shopify_us_raw": {
                    "enabled": True,
                    "tables": {
                        "orders": {
                            "enabled": True,
                            "sync_mode": "SOFT_DELETE",
                            "columns": {
                                "id": {"enabled": True},
                                "total_price": {"enabled": True},
                                "created_at": {"enabled": True},
                                "customer_id": {"enabled": True}
                            }
                        },
                        "customers": {
                            "enabled": True,
                            "sync_mode": "SOFT_DELETE",
                            "columns": {
                                "id": {"enabled": True, "description": "Customer ID"},
                                "email": {"enabled": True, "description": "Email"},
                                "first_name": {"enabled": True, "description": "Given name"},
                                "last_name": {"enabled": True, "description": "Family name"},
                                # Newly detected in Shopify API but currently disabled in Fivetran sync
                                "phone_number": {"enabled": False, "description": "Customer phone"},
                                "loyalty_tier": {"enabled": False, "description": "Loyalty program membership"},
                                "sizing_feedback": {"enabled": False, "description": "Customer sizing notes (useful for return auditing)"}
                            }
                        }
                    }
                }
            },
            "shopify_eu": {
                "shopify_eu_raw": {
                    "enabled": True,
                    "tables": {
                        "orders": {
                            "enabled": True,
                            "columns": {
                                "id": {"enabled": True},
                                "total_price": {"enabled": True}
                            }
                        }
                    }
                }
            }
        }

        # Business metrics used by Cockpit View
        self.revenue_metrics = {
            "shopify_us_gross": 14200.0,
            "shopify_eu_gross": 8500.0, # Currently stale (not syncing)
            "stripe_refunds": 1750.0,
            "calculated_at": "2026-06-11T02:15:00Z"
        }

        self.product_return_rates = {
            "Red Hoodie": {"sold": 12, "returned": 3, "reason": "Sizing runs small"},
            "Blue Jeans": {"sold": 88, "returned": 4, "reason": "Style preference"},
            "Green T-Shirt": {"sold": 150, "returned": 3, "reason": "Defective stitching"}
        }

        # Sync activity logs
        self.activity_logs = [
            {"timestamp": "2026-06-11T02:15:00Z", "connector_id": "stripe_payments", "message": "Stripe charges sync completed. Synced 102 transactions."},
            {"timestamp": "2026-06-11T02:00:00Z", "connector_id": "shopify_us", "message": "Shopify US orders sync completed. Warning: 3 new schema columns detected in 'customers' table."},
            {"timestamp": "2026-06-11T01:00:00Z", "connector_id": "shopify_eu", "message": "Shopify EU sync failed: Store Access Token expired or revoked."},
            {"timestamp": "2026-06-11T00:30:00Z", "connector_id": "dbt_transform", "message": "dbt project 'return_revenue_analytics' run completed with 4 models updated."}
        ]

    def list_connections(self) -> Dict[str, Any]:
        """Simulate list_connections MCP tool / REST API."""
        return {
            "code": "Success",
            "data": {
                "items": list(self.connections.values())
            }
        }

    def get_connection_details(self, connection_id: str) -> Dict[str, Any]:
        """Simulate get_connection_details MCP tool."""
        if connection_id not in self.connections:
            return {"code": "NotFound", "message": f"Connection '{connection_id}' not found"}
        return {
            "code": "Success",
            "data": self.connections[connection_id]
        }

    def modify_connection(self, connection_id: str, request_body: Dict[str, Any]) -> Dict[str, Any]:
        """Simulate modify_connection MCP tool."""
        if connection_id not in self.connections:
            return {"code": "NotFound", "message": f"Connection '{connection_id}' not found"}

        conn = self.connections[connection_id]
        
        # Update config fields
        if "config" in request_body:
            conn["config"].update(request_body["config"])
            
            # If Shopify EU credentials are fixed, heal connection
            if connection_id == "shopify_eu" and "shop" in request_body["config"]:
                conn["status"]["setup_state"] = "CONNECTED"
                conn["status"]["setup_tests"][0]["status"] = "SUCCESS"
                conn["status"]["setup_tests"][0]["message"] = "OAuth store access token verified."
                conn["status"]["update_state"] = "SUCCESS"
                conn["paused"] = False
                conn["succeeded_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                self.activity_logs.append({
                    "timestamp": conn["succeeded_at"],
                    "connector_id": "shopify_eu",
                    "message": "Shopify EU storefront token reconnected. Connection healed."
                })
                # Simulate dbt merging the new EU revenue numbers
                self.revenue_metrics["shopify_eu_gross"] = 9200.0 # Simulated update
                logger.info("Shopify EU connector credentials updated and healed.")

        # Update root-level fields
        for key in ["sync_frequency", "paused", "schedule_type"]:
            if key in request_body:
                conn[key] = request_body[key]
                if key == "paused":
                    conn["status"]["sync_state"] = "PAUSED" if request_body[key] else "SCHEDULED"

        return {
            "code": "Success",
            "data": conn
        }

    def sync_connection(self, connection_id: str, request_body: Dict[str, Any] = None) -> Dict[str, Any]:
        """Simulate sync_connection MCP tool."""
        if connection_id not in self.connections:
            return {"code": "NotFound", "message": f"Connection '{connection_id}' not found"}

        conn = self.connections[connection_id]
        
        if connection_id == "shopify_eu" and conn["status"]["setup_state"] == "FAILED":
            return {
                "code": "ValidationError",
                "message": "Cannot trigger sync on a broken connection. Please reconnect credentials first."
            }

        conn["status"]["sync_state"] = "SYNCING"
        now_str = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        self.activity_logs.append({
            "timestamp": now_str,
            "connector_id": connection_id,
            "message": f"Manual sync triggered for {connection_id}."
        })

        return {
            "code": "Success",
            "message": "Sync triggered successfully",
            "data": conn
        }

    def generate_connect_card(self, connection_id: str) -> Dict[str, Any]:
        """Simulate generate_connect_card MCP tool."""
        if connection_id not in self.connections:
            return {"code": "NotFound", "message": f"Connection '{connection_id}' not found"}
        
        now_str = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        self.activity_logs.append({
            "timestamp": now_str,
            "connector_id": connection_id,
            "message": f"Connect Card generated for {connection_id}."
        })
        
        return {
            "code": "Success",
            "data": {
                "connect_card_token": f"fvt_token_{connection_id}_12345",
                "uri": f"https://fivetran.com/connect-card/setup?token=fvt_token_{connection_id}_12345"
            }
        }

    def provision_quickstart_models(self, connection_id: str) -> Dict[str, Any]:
        """Simulate creating quickstart dbt models via MCP tool."""
        if connection_id not in self.connections:
            return {"code": "NotFound", "message": f"Connection '{connection_id}' not found"}
        
        self.quickstart_models[connection_id] = "PROVISIONED"
        now_str = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        self.activity_logs.append({
            "timestamp": now_str,
            "connector_id": connection_id,
            "message": f"Fivetran Quickstart dbt package deployed automatically for {connection_id}."
        })
        
        return {
            "code": "Success",
            "message": f"Quickstart provisioned for {connection_id}",
            "data": {
                "status": "PROVISIONED"
            }
        }

    def get_tenant_summary(self) -> Dict[str, Any]:
        """Return tenant metadata used by the UI to prove workspace isolation."""
        return {
            "id": self.tenant_id,
            "name": self.tenant_name,
            "connection_count": len(self.connections),
            "latest_activity_at": self.get_logs()[0]["timestamp"] if self.activity_logs else None,
        }

    def get_connection_schema_config(self, connection_id: str) -> Dict[str, Any]:
        """Simulate get_connection_schema_config MCP tool."""
        if connection_id not in self.schema_configs:
            return {"code": "Success", "data": {"enabled": True, "tables": {}}}
        return {
            "code": "Success",
            "data": self.schema_configs[connection_id]
        }

    def modify_connection_schema_config(self, connection_id: str, request_body: Dict[str, Any]) -> Dict[str, Any]:
        """Simulate modify_connection_schema_config MCP tool."""
        if connection_id not in self.schema_configs:
            return {"code": "NotFound", "message": f"Connection schema config for '{connection_id}' not found"}

        schema_dict = self.schema_configs[connection_id]
        
        for schema_name, schema_update in request_body.items():
            if schema_name in schema_dict:
                tables_update = schema_update.get("tables", {})
                for table_name, table_update in tables_update.items():
                    if table_name in schema_dict[schema_name]["tables"]:
                        columns_update = table_update.get("columns", {})
                        for col_name, col_update in columns_update.items():
                            if col_name in schema_dict[schema_name]["tables"][table_name]["columns"]:
                                schema_dict[schema_name]["tables"][table_name]["columns"][col_name]["enabled"] = col_update.get("enabled", True)
                                logger.info(f"Updated column {schema_name}.{table_name}.{col_name} enabled={col_update.get('enabled')}")
        
        # If shopify_us schema config is updated and new columns enabled, resolve warning!
        if connection_id == "shopify_us":
            cust_cols = schema_dict["shopify_us_raw"]["tables"]["customers"]["columns"]
            all_new_cols_enabled = cust_cols["phone_number"]["enabled"] and cust_cols["loyalty_tier"]["enabled"] and cust_cols["sizing_feedback"]["enabled"]
            if all_new_cols_enabled:
                self.connections["shopify_us"]["status"]["update_state"] = "SUCCESS"
                self.connections["shopify_us"]["succeeded_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                self.activity_logs.append({
                    "timestamp": self.connections["shopify_us"]["succeeded_at"],
                    "connector_id": "shopify_us",
                    "message": "Shopify US customer schema updated. Schema warning resolved."
                })
                logger.info("Shopify US schema warning resolved by enabling new columns.")

        return {
            "code": "Success",
            "data": schema_dict
        }

    # --- Business CFO Metric Helpers ---
    def get_revenue_metrics(self) -> Dict[str, Any]:
        """Simulate business KPIs computed by dbt model runs."""
        # Calculate totals
        shopify_gross = self.revenue_metrics["shopify_us_gross"]
        # If Shopify EU is active, include its revenue, otherwise it's stale/excluded from current WH model
        if self.connections["shopify_eu"]["status"]["setup_state"] == "CONNECTED":
            shopify_gross += self.revenue_metrics["shopify_eu_gross"]

        stripe_refunds = self.revenue_metrics["stripe_refunds"]
        net_revenue = shopify_gross - stripe_refunds

        return {
            "shopify_us_sales": self.revenue_metrics["shopify_us_gross"],
            "shopify_eu_sales": self.revenue_metrics["shopify_eu_gross"] if self.connections["shopify_eu"]["status"]["setup_state"] == "CONNECTED" else 0.0,
            "stripe_refunds": stripe_refunds,
            "net_revenue": net_revenue,
            "is_eu_syncing": self.connections["shopify_eu"]["status"]["setup_state"] == "CONNECTED"
        }

    def get_return_rates(self) -> Dict[str, Any]:
        """Simulate return metrics showing product refund cadence."""
        return self.product_return_rates

    def get_logs(self):
        """Get recent activity logs."""
        return sorted(self.activity_logs, key=lambda x: x["timestamp"], reverse=True)
