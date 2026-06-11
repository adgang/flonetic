import React, { useState, useEffect, useRef } from 'react';
import {
  Database,
  Play,
  CheckCircle2,
  XCircle,
  Send,
  Settings,
  Sparkles,
  RefreshCw,
  Terminal,
  ChevronDown,
  ChevronUp,
  ShieldCheck,
  HelpCircle,
  TrendingUp,
  AlertTriangle,
  LogIn,
  Store,
  UserCircle,
  UserPlus,
} from 'lucide-react';
import './App.css';

interface Connection {
  id: string;
  group_id: string;
  service: string;
  schema: string;
  sync_frequency: number;
  schedule_type: string;
  paused: boolean;
  status: {
    setup_state: string;
    sync_state: string;
    update_state: string;
    is_historical_sync: boolean;
    setup_tests: Array<{
      name: string;
      status: string;
      message: string;
    }>;
  };
  config: Record<string, any>;
  created_at: string;
  succeeded_at: string | null;
  failed_at: string | null;
}

interface ActivityLog {
  timestamp: string;
  connector_id: string;
  message: string;
}

interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  trace?: Array<{
    tool: string;
    arguments: Record<string, any>;
    status: string;
    result?: any;
    error?: string;
  }>;
}

interface KPIs {
  revenue: {
    shopify_us_sales: number;
    shopify_eu_sales: number;
    stripe_refunds: number;
    net_revenue: number;
    is_eu_syncing: boolean;
  };
  returns: Record<
    string,
    {
      sold: number;
      returned: number;
      reason: string;
    }
  >;
}

interface QuickstartModels {
  shopify_us?: string;
  shopify_eu?: string;
  stripe_payments?: string;
}

interface Tenant {
  id: string;
  name: string;
  segment: string;
  simulate: boolean;
  has_credentials: boolean;
}

interface OwnerProfile {
  name: string;
  email: string;
}

interface OwnedStore {
  id: string;
  name: string;
  region: string;
  shop_domain: string;
  connection_id: string;
  fivetran_connection_id?: string | null;
  service: string;
  connection_status: string;
  sync_status: string;
  schema_status: string;
  last_synced_at: string | null;
}

export default function App() {
  // Application State
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [activeTenantId, setActiveTenantId] = useState<string>('northstar');
  const [activeTenant, setActiveTenant] = useState<Tenant | null>(null);
  const [ownerSession, setOwnerSession] = useState<OwnerProfile | null>(null);
  const [ownedStores, setOwnedStores] = useState<OwnedStore[]>([]);
  const [loginLoading, setLoginLoading] = useState<boolean>(false);
  const [signupLoading, setSignupLoading] = useState<boolean>(false);
  const [signupForm, setSignupForm] = useState({
    owner_name: '',
    owner_email: '',
    business_name: '',
    shop_domain: '',
  });
  const [signupError, setSignupError] = useState<string | null>(null);
  const [simulate, setSimulate] = useState<boolean>(true);
  const [hasCredentials, setHasCredentials] = useState<boolean>(false);
  const [connections, setConnections] = useState<Connection[]>([]);
  const [logs, setLogs] = useState<ActivityLog[]>([]);
  const [kpis, setKpis] = useState<KPIs>({
    revenue: {
      shopify_us_sales: 0,
      shopify_eu_sales: 0,
      stripe_refunds: 0,
      net_revenue: 0,
      is_eu_syncing: false,
    },
    returns: {},
  });
  const [quickstarts, setQuickstarts] = useState<QuickstartModels>({});

  const [selectedConnectorId, setSelectedConnectorId] = useState<string | null>(
    null,
  );
  const [activeTab, setActiveTab] = useState<'cockpit' | 'pipeline'>('cockpit');

  // Settings Overlay State
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [onboardingOpen, setOnboardingOpen] = useState<boolean>(false);
  const [connectCardUrl, setConnectCardUrl] = useState<string | null>(null);
  const [onboardingTarget, setOnboardingTarget] = useState<string | null>(null);
  const [onboardingError, setOnboardingError] = useState<string | null>(null);
  const [onboardingLoading, setOnboardingLoading] = useState<boolean>(false);
  const [setupLoadingTarget, setSetupLoadingTarget] = useState<string | null>(
    null,
  );
  const [provisioningQuickstart, setProvisioningQuickstart] =
    useState<boolean>(false);
  const [fivetranKey, setFivetranKey] = useState<string>('');
  const [fivetranSecret, setFivetranSecret] = useState<string>('');
  const [geminiKey, setGeminiKey] = useState<string>('');

  // Chat State
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState<string>('');
  const [chatLoading, setChatLoading] = useState<boolean>(false);
  const [chatSessionId, setChatSessionId] = useState<string | null>(null);
  const [expandedTraceIndex, setExpandedTraceIndex] = useState<number | null>(
    null,
  );

  // Refs
  const chatEndRef = useRef<HTMLDivElement>(null);

  const buildSignupDefaults = (tenantList: Tenant[]) => {
    const nextStoreNumber =
      tenantList.reduce((max, tenant) => {
        const match = tenant.id.match(/^store[_-]?(\d+)$/i);
        if (!match) return max;
        return Math.max(max, Number(match[1]));
      }, 0) + 1;
    const displayName = `Store${nextStoreNumber}`;

    return {
      owner_name: `${displayName} Owner`,
      owner_email: `owner@${displayName.toLowerCase()}.com`,
      business_name: displayName,
      shop_domain: 'yesbero.myshopify.com',
    };
  };

  const apiFetch = (
    url: string,
    init: RequestInit = {},
    tenantId = activeTenantId,
  ) => {
    const headers = new Headers(init.headers);
    headers.set('X-Flonetic-Tenant', tenantId);
    return fetch(url, {
      ...init,
      headers,
    });
  };

  const fetchTenants = async () => {
    try {
      const res = await fetch('/api/tenants');
      if (res.ok) {
        const data = await res.json();
        const tenantList = data.tenants || [];
        setTenants(tenantList);
        setSignupForm((prev) =>
          prev.owner_email ? prev : buildSignupDefaults(tenantList),
        );
      }
    } catch (e) {
      console.error('Failed to fetch tenants', e);
    }
  };

  const fetchOwnerProfile = async (tenantId = activeTenantId) => {
    const res = await apiFetch('/api/me', {}, tenantId);
    if (!res.ok) return null;
    const data = await res.json();
    setOwnedStores(data.stores || []);
    return data.owner || null;
  };

  const handleOwnerLogin = async () => {
    setLoginLoading(true);
    try {
      const owner = await fetchOwnerProfile();
      if (owner) {
        setOwnerSession(owner);
        fetchState();
      }
    } catch (e) {
      console.error('Failed to login owner', e);
    } finally {
      setLoginLoading(false);
    }
  };

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    setSignupLoading(true);
    setSignupError(null);
    try {
      const res = await fetch('/api/signup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(signupForm),
      });
      if (!res.ok) {
        let reason = 'Failed to create workspace';
        try {
          const payload = await res.json();
          reason = payload.detail
            ? typeof payload.detail === 'string'
              ? payload.detail
              : JSON.stringify(payload.detail)
            : reason;
        } catch (_error) {
          reason = `Failed to create workspace (${res.status} ${res.statusText})`;
        }
        setSignupError(reason);
        return;
      }
      const data = await res.json();
      setOwnerSession(data.owner || null);
      setOwnedStores(data.stores || []);
      setActiveTenantId(data.tenant.id);
      setActiveTenant(data.tenant);
      await fetchTenants();
      await fetchState(data.tenant.id);
    } catch (error) {
      console.error('Failed to sign up owner', error);
      setSignupError('Could not create owner workspace');
    } finally {
      setSignupLoading(false);
    }
  };

  const handleOwnerLogout = () => {
    setOwnerSession(null);
    setOwnedStores([]);
    setMessages([]);
    setChatSessionId(null);
    setSelectedConnectorId(null);
  };

  const handleCreateWorkspace = () => {
    setOwnerSession(null);
    setOwnedStores([]);
    setMessages([]);
    setChatSessionId(null);
    setSignupLoading(false);
    setSignupError(null);
    setSignupForm(buildSignupDefaults(tenants));
    setSelectedConnectorId(null);
  };

  // Poll system state
  const fetchState = async (tenantId = activeTenantId) => {
    try {
      const res = await apiFetch('/api/state', {}, tenantId);
      if (res.ok) {
        const data = await res.json();
        setActiveTenant(data.tenant || null);
        setConnections(data.connections);
        setLogs(data.logs);
        setSimulate(data.simulate);
        setHasCredentials(data.has_credentials);
        if (data.kpis) {
          setKpis(data.kpis);
        }
        if (data.quickstart_models) {
          setQuickstarts(data.quickstart_models);
        }
        if (ownerSession) {
          fetchOwnerProfile(tenantId).catch((e) =>
            console.error('Failed to refresh owner stores', e),
          );
        }
      }
    } catch (e) {
      console.error('Failed to fetch backend state', e);
    }
  };

  useEffect(() => {
    fetchTenants();
  }, []);

  useEffect(() => {
    fetchState();
    const interval = setInterval(fetchState, 3000);
    return () => clearInterval(interval);
  }, [activeTenantId]);

  useEffect(() => {
    setMessages([]);
    setChatSessionId(null);
    setSelectedConnectorId(null);
    setOnboardingOpen(false);
    setConnectCardUrl(null);
    setOnboardingTarget(null);
    setOnboardingError(null);
    setOnboardingLoading(false);
    if (ownerSession) {
      fetchOwnerProfile()
        .then((owner) => {
          if (owner) setOwnerSession(owner);
        })
        .catch((e) => console.error('Failed to refresh owner profile', e));
    }
  }, [activeTenantId]);

  // Autoscroll chat
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, chatLoading]);

  // Handle settings submit
  const saveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await apiFetch('/api/mode', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          simulate: simulate,
          fivetran_api_key: fivetranKey || null,
          fivetran_api_secret: fivetranSecret || null,
          gemini_api_key: geminiKey || null,
        }),
      });
      if (res.ok) {
        setSettingsOpen(false);
        fetchState();
      } else {
        alert('Failed to update backend settings');
      }
    } catch (err) {
      console.error(err);
      alert('Error connecting to backend');
    }
  };

  // Toggle simulate mode directly
  const toggleMode = async (simVal: boolean) => {
    setSimulate(simVal);
    try {
      await apiFetch('/api/mode', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ simulate: simVal }),
      });
      fetchState();
    } catch (err) {
      console.error(err);
    }
  };

  // Handle manual connector sync
  const triggerSync = async (connId: string) => {
    try {
      const res = await apiFetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: `Sync connection ${connId}`,
          history: [],
        }),
      });
      if (res.ok) {
        fetchState();
      }
    } catch (e) {
      console.error(e);
    }
  };

  const flowgentSetupErrorMessage = (detail: unknown) => {
    if (typeof detail === 'string') {
      return detail;
    }
    if (
      detail &&
      typeof detail === 'object' &&
      'message' in detail &&
      typeof detail.message === 'string'
    ) {
      if (
        'retry_after_seconds' in detail &&
        typeof detail.retry_after_seconds === 'number'
      ) {
        const minutes = Math.max(1, Math.ceil(detail.retry_after_seconds / 60));
        return `${detail.message} Try again in about ${minutes} minute${minutes === 1 ? '' : 's'}.`;
      }
      if (
        'retry_after_at' in detail &&
        typeof detail.retry_after_at === 'string'
      ) {
        return `${detail.message} Try again after ${detail.retry_after_at}.`;
      }
      return detail.message;
    }
    return 'Flowgent could not prepare the live data-flow source.';
  };

  const handleSetupFlowgent = async (connId: string) => {
    setSetupLoadingTarget(connId);
    setOnboardingTarget(connId);
    setOnboardingError(null);
    setConnectCardUrl(null);
    try {
      const res = await apiFetch('/api/setup_flowgent', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ connection_id: connId }),
      });
      const data = await res.json();
      if (!res.ok) {
        setOnboardingError(flowgentSetupErrorMessage(data.detail));
        setOnboardingOpen(true);
        return;
      }
      setOwnedStores(data.stores || []);
      setActiveTenant(data.tenant || activeTenant);
      await fetchTenants();
      await fetchState();
    } catch (e) {
      console.error(e);
      setOnboardingError(
        'Could not reach the Flonetic backend. Ensure the API server is running with `uv run -m flonetic_server.main`.',
      );
      setOnboardingOpen(true);
    } finally {
      setSetupLoadingTarget(null);
    }
  };

  // Handle Connect Card Flow
  const handleConnectCard = async (connId: string) => {
    setOnboardingTarget(connId);
    setOnboardingError(null);
    setConnectCardUrl(null);
    setOnboardingLoading(true);
    setOnboardingOpen(true);
    const connectCardErrorMessage = (detail: unknown) => {
      if (typeof detail === 'string') {
        return detail.split('\n')[0];
      }
      if (
        detail &&
        typeof detail === 'object' &&
        'message' in detail &&
        typeof detail.message === 'string'
      ) {
        return detail.message.split('\n')[0];
      }
      return 'Fivetran could not create a Shopify authorization card.';
    };
    try {
      const res = await apiFetch('/api/connect_card', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ connection_id: connId }),
      });
      if (res.ok) {
        const data = await res.json();
        setConnectCardUrl(data.data.uri);
      } else {
        const data = await res.json();
        setOnboardingError(connectCardErrorMessage(data.detail));
      }
    } catch (e) {
      console.error(e);
      setOnboardingError(
        'Could not reach the Flonetic backend. Ensure the API server is running with `uv run -m flonetic_server.main`.',
      );
    } finally {
      setOnboardingLoading(false);
    }
  };

  // Handle Connect Card Success & Quickstart Provisioning
  const finishOnboarding = async () => {
    setOnboardingOpen(false);
    setConnectCardUrl(null);
    setOnboardingError(null);
    if (!onboardingTarget) return;

    setProvisioningQuickstart(true);
    try {
      // Automatically provision Quickstart models post-onboarding
      const res = await apiFetch('/api/provision_quickstarts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ connection_id: onboardingTarget }),
      });
      if (res.ok) {
        fetchState();
      }
    } catch (e) {
      console.error('Failed to provision quickstarts', e);
    } finally {
      setProvisioningQuickstart(false);
      setOnboardingTarget(null);
    }
  };

  // Handle Chat Submit
  const handleChatSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim() || chatLoading) return;

    const userMsg = chatInput.trim();
    setChatInput('');
    setChatLoading(true);

    const historyPayload = messages.map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, { role: 'user', content: userMsg }]);

    try {
      const res = await apiFetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: userMsg,
          history: historyPayload,
          session_id: chatSessionId,
          user_id: ownerSession?.email,
        }),
      });

      if (res.ok) {
        const data = await res.json();
        setChatSessionId(data.session_id || chatSessionId);
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: data.response,
            trace: data.trace,
          },
        ]);
        if (data.state) {
          setConnections(data.state.connections);
          setLogs(data.state.logs);
          if (data.state.kpis) {
            setKpis(data.state.kpis);
          }
        }
      } else {
        const errData = await res.json();
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: `⚠️ Error: ${errData.detail || 'Failed to complete request.'}`,
          },
        ]);
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `⚠️ Error: Could not connect to FastAPI server. Run uv run -m flonetic_server.main.`,
        },
      ]);
    } finally {
      setChatLoading(false);
    }
  };

  const sendSuggestion = (text: string) => {
    setChatInput(text);
  };

  const selectedConnector = connections.find(
    (c) => c.id === selectedConnectorId,
  );
  const currentLoginTenant =
    tenants.find((tenant) => tenant.id === activeTenantId) || activeTenant;
  const isSimulationMode = simulate;
  const modeLabel = isSimulationMode ? 'Simulation Mode' : 'Live Fivetran Mode';
  const modeHelperText = isSimulationMode
    ? 'Sandbox data and simulated connectors'
    : 'Live credentials and live connector state';
  const connectedStoreCount = ownedStores.filter((store) =>
    isSimulationMode
      ? store.connection_status === 'CONNECTED'
      : Boolean(store.fivetran_connection_id),
  ).length;
  const connectionSummary = isSimulationMode
    ? `${connectedStoreCount} of ${ownedStores.length} storefronts connected in simulation`
    : `${connectedStoreCount} of ${ownedStores.length} storefronts with a live source created`;
  const connectorDisplayName = (connId: string) => {
    const normalized = connId.toLowerCase();
    if (normalized === 'shopify_us' || normalized === 'shopify_eu') {
      return 'Shopify storefront';
    }
    if (normalized === 'stripe_payments') {
      return 'Stripe payments';
    }
    if (normalized === 'square_payments') {
      return 'Square payments';
    }
    return connId.replace('_', ' ');
  };

  const resolveStoreConnectionState = (store: OwnedStore) => {
    if (isSimulationMode) {
      const isConnected = store.connection_status === 'CONNECTED';
      const hasWarning = store.schema_status === 'WARNING';
      return {
        statusLabel: isConnected ? 'Connected' : 'Reconnect needed',
        statusClass: isConnected ? 'success' : 'danger',
        metaLabel: hasWarning ? 'Schema warning' : 'Schema ok',
        actionLabel: isConnected ? 'Reconnect Shopify' : 'Login to Shopify',
        actionClass: isConnected
          ? 'sec-btn store-action'
          : 'primary-btn store-action',
      };
    }

    const statusIsCredentialsProvided =
      store.connection_status === 'CREDENTIALS_PROVIDED';
    if (store.fivetran_connection_id) {
      return {
        statusLabel: 'Source created',
        statusClass: 'info',
        metaLabel: 'Authorization required',
        actionLabel: 'Authorize Shopify',
        actionClass: 'primary-btn store-action',
      };
    }
    if (statusIsCredentialsProvided) {
      return {
        statusLabel: 'API credentials configured',
        statusClass: 'info',
        metaLabel: 'Create source to continue',
        actionLabel: 'Setup Flowgent',
        actionClass: 'primary-btn store-action',
      };
    }
    return {
      statusLabel: 'Not configured',
      statusClass: 'danger',
      metaLabel: 'Add Fivetran API credentials in settings',
      actionLabel: 'Setup Flowgent',
      actionClass: 'primary-btn store-action',
    };
  };

  const onboardingSourceLabel = onboardingTarget
    ? connectorDisplayName(onboardingTarget)
    : 'Shopify storefront';
  const closeOnboarding = () => {
    setOnboardingOpen(false);
    setConnectCardUrl(null);
    setOnboardingError(null);
    setOnboardingTarget(null);
    setOnboardingLoading(false);
  };

  return (
    <div className="app-container">
      {/* Header Bar */}
      <header className="app-header glass-panel">
        <div className="header-brand">
          <div className="logo-glow">
            <Database className="logo-icon" />
          </div>
          <div>
            <h1>Flonetic</h1>
            <p className="tagline">E-Commerce CFO & Pipeline Co-pilot</p>
          </div>
        </div>

        {/* Global mode/status */}
        <div className="header-status">
          <label className="tenant-switcher">
            <span>Workspace</span>
            <select
              value={activeTenantId}
              onChange={(event) => setActiveTenantId(event.target.value)}
            >
              {tenants.map((tenant) => (
                <option key={tenant.id} value={tenant.id}>
                  {tenant.name}
                </option>
              ))}
            </select>
            {activeTenant && <small>{activeTenant.segment}</small>}
          </label>

          <div className="mode-toggle-group">
            <button
              onClick={() => toggleMode(true)}
              className={`mode-btn ${simulate ? 'active' : ''}`}
            >
              Simulation Mode
            </button>
            <button
              onClick={() => toggleMode(false)}
              className={`mode-btn ${!simulate ? 'active' : ''}`}
            >
              Live Fivetran
            </button>
          </div>

          <span
            className={`status-badge ${isSimulationMode ? 'info' : 'success'}`}
          >
            <Sparkles className="badge-icon" />
            {modeLabel} ({modeHelperText})
          </span>

          <div className="connection-badges">
            {ownerSession && (
              <span className="status-badge success">
                <UserCircle className="badge-icon" />
                {ownerSession.name}
              </span>
            )}
            <span
              className={`status-badge ${simulate ? 'info' : hasCredentials ? 'success' : 'danger'}`}
            >
              <ShieldCheck className="badge-icon" />
              {simulate
                ? 'Offline Simulator'
                : hasCredentials
                  ? 'Live Fivetran Linked'
                  : 'Fivetran Credentials Required'}
            </span>
          </div>

          <button
            onClick={() => setSettingsOpen(true)}
            className="icon-btn"
            title="Settings"
          >
            <Settings className="btn-icon" />
          </button>
          {ownerSession && (
            <button
              onClick={handleCreateWorkspace}
              className="icon-btn-text"
              title="Create new workspace"
            >
              <UserPlus size={14} />
              Create new workspace
            </button>
          )}
          {ownerSession && (
            <button
              onClick={handleOwnerLogout}
              className="icon-btn-text"
              title="Sign out"
            >
              Sign out
            </button>
          )}
        </div>
      </header>

      {!ownerSession ? (
        <main className="login-shell">
          <section className="owner-login-panel glass-panel">
            <div className="login-mark">
              <UserCircle size={42} />
            </div>
            <div className="login-copy">
              <span className="section-eyebrow">Store owner access</span>
              <h2>Sign in to manage your commerce pipelines</h2>
              <p>
                Continue into {currentLoginTenant?.name || 'your workspace'} to
                review owned Shopify stores and connect each storefront through
                Fivetran.
              </p>
            </div>

            <div className="login-context">
              <div>
                <span className="context-label">Workspace</span>
                <strong>{currentLoginTenant?.name || 'Loading...'}</strong>
              </div>
              <div>
                <span className="context-label">Segment</span>
                <strong>{currentLoginTenant?.segment || 'Merchant'}</strong>
              </div>
            </div>

            <button
              onClick={handleOwnerLogin}
              disabled={loginLoading}
              className="primary-btn owner-login-btn button-pulse"
            >
              <LogIn size={16} />
              {loginLoading ? 'Signing in...' : 'Continue as store owner'}
            </button>

            <form onSubmit={handleSignup} className="signup-form">
              <div className="signup-divider">
                <span>Create a new workspace</span>
              </div>
              <div className="signup-grid">
                <input
                  required
                  value={signupForm.owner_name}
                  onChange={(e) =>
                    setSignupForm((prev) => ({
                      ...prev,
                      owner_name: e.target.value,
                    }))
                  }
                  placeholder="Owner name"
                  className="form-input glass-panel"
                />
                <input
                  required
                  type="email"
                  value={signupForm.owner_email}
                  onChange={(e) =>
                    setSignupForm((prev) => ({
                      ...prev,
                      owner_email: e.target.value,
                    }))
                  }
                  placeholder="Owner email"
                  className="form-input glass-panel"
                />
                <input
                  required
                  value={signupForm.business_name}
                  onChange={(e) =>
                    setSignupForm((prev) => ({
                      ...prev,
                      business_name: e.target.value,
                    }))
                  }
                  placeholder="Business name"
                  className="form-input glass-panel"
                />
                <input
                  required
                  value={signupForm.shop_domain}
                  onChange={(e) =>
                    setSignupForm((prev) => ({
                      ...prev,
                      shop_domain: e.target.value,
                    }))
                  }
                  placeholder="your-store.myshopify.com"
                  className="form-input glass-panel"
                />
              </div>
              <button
                type="submit"
                disabled={signupLoading}
                className="sec-btn signup-btn"
              >
                {signupLoading ? 'Creating workspace...' : 'Sign up'}
              </button>
              {signupError && (
                <div className="signup-error" role="alert">
                  <AlertTriangle size={14} />
                  <span>{signupError}</span>
                </div>
              )}
            </form>
          </section>
        </main>
      ) : (
        <main className="main-content">
          {/* Left Pane - Console Viewer */}
          <section className="visualizer-pane glass-panel">
            <div className="pane-header tabs-header">
              <div className="view-tabs">
                <button
                  onClick={() => setActiveTab('cockpit')}
                  className={`tab-btn ${activeTab === 'cockpit' ? 'active' : ''}`}
                >
                  <TrendingUp size={14} />{' '}
                  {isSimulationMode
                    ? 'Simulation CFO Cockpit'
                    : 'Live CFO Cockpit'}
                </button>
                <button
                  onClick={() => setActiveTab('pipeline')}
                  className={`tab-btn ${activeTab === 'pipeline' ? 'active' : ''}`}
                >
                  <Database size={14} />{' '}
                  {isSimulationMode
                    ? 'Technical Data Simulation'
                    : 'Live Data Pipeline'}
                </button>
              </div>
              <button className="icon-btn-text" onClick={() => fetchState()}>
                <RefreshCw size={12} /> Sync State
              </button>
            </div>

            {activeTab === 'cockpit' ? (
              /* ==========================================
               TAB 1: BUSINESS CFO COCKPIT VIEW
               ========================================== */
              <div className="cockpit-container">
                <div className="owned-stores-panel glass-panel">
                  <div className="owned-stores-summary">
                    <span className="section-eyebrow">
                      Owned Shopify stores
                    </span>
                    <h2>{activeTenant?.name || currentLoginTenant?.name}</h2>
                    <p>{connectionSummary}</p>
                  </div>
                  <div className="owned-store-grid">
                    {ownedStores.map((store) => {
                      const storeState = resolveStoreConnectionState(store);
                      return (
                        <div
                          key={store.id}
                          className={`owned-store-card ${storeState.statusClass}`}
                        >
                          <div className="owned-store-topline">
                            <Store size={18} />
                            <span
                              className={`mini-status ${storeState.statusClass}`}
                            >
                              {storeState.statusLabel}
                            </span>
                          </div>
                          <h3>{store.name}</h3>
                          <p>{store.shop_domain}</p>
                          <div className="owned-store-meta">
                            <span>{store.region}</span>
                            <span>{storeState.metaLabel}</span>
                          </div>
                          <button
                            onClick={() => {
                              if (
                                isSimulationMode ||
                                store.fivetran_connection_id
                              ) {
                                handleConnectCard(store.connection_id);
                                return;
                              }
                              handleSetupFlowgent(store.connection_id);
                            }}
                            disabled={
                              setupLoadingTarget === store.connection_id
                            }
                            className={storeState.actionClass}
                          >
                            {setupLoadingTarget === store.connection_id
                              ? 'Setting up...'
                              : storeState.actionLabel}
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {isSimulationMode ? (
                  <>
                    {/* Financial KPI Dashboard Cards */}
                    <div className="kpi-row">
                      <div className="kpi-card glass-panel highlight">
                        <span className="kpi-lbl">
                          Consolidated Net Revenue
                        </span>
                        <span className="kpi-val">
                          ${kpis.revenue.net_revenue?.toLocaleString()}
                        </span>
                        <span className="kpi-desc">
                          Shopify Store Sales minus Stripe Refunds
                        </span>
                      </div>

                      <div className="kpi-card glass-panel">
                        <span className="kpi-lbl">Shopify Source A Gross</span>
                        <span className="kpi-val text-success">
                          ${kpis.revenue.shopify_us_sales?.toLocaleString()}
                        </span>
                        <span className="kpi-desc">
                          Status: <b>Active</b>
                        </span>
                      </div>

                      <div className="kpi-card glass-panel">
                        <span className="kpi-lbl">Shopify Source B Gross</span>
                        {kpis.revenue.is_eu_syncing ? (
                          <span className="kpi-val text-success">
                            ${kpis.revenue.shopify_eu_sales?.toLocaleString()}
                          </span>
                        ) : (
                          <span className="kpi-val text-danger">
                            Stale ($0.00)
                          </span>
                        )}
                        <span className="kpi-desc">
                          Status:{' '}
                          <b
                            className={
                              kpis.revenue.is_eu_syncing
                                ? 'text-success'
                                : 'text-danger'
                            }
                          >
                            {kpis.revenue.is_eu_syncing
                              ? 'Active'
                              : 'Offline / Error'}
                          </b>
                        </span>
                      </div>

                      <div className="kpi-card glass-panel">
                        <span className="kpi-lbl">Stripe Refunds</span>
                        <span className="kpi-val text-warning">
                          -${kpis.revenue.stripe_refunds?.toLocaleString()}
                        </span>
                        <span className="kpi-desc">
                          Status: <b>Active</b>
                        </span>
                      </div>
                    </div>

                    {/* Product Return rates & refund cadence */}
                    <div className="dashboard-grid">
                      <div className="metrics-box glass-panel">
                        <span className="lbl">
                          Product Return Cadence Analysis
                        </span>
                        <div className="product-return-list">
                          <div className="return-row header">
                            <span>Product Name</span>
                            <span>Refund Cadence</span>
                            <span>Return Rate</span>
                            <span>Dominant Reason</span>
                          </div>

                          {Object.entries(kpis.returns || {}).map(
                            ([name, val]) => {
                              const rate = (val.returned / val.sold) * 100;
                              const hasAlert = rate >= 15;
                              return (
                                <div
                                  key={name}
                                  className={`return-row ${hasAlert ? 'alert-row' : ''}`}
                                >
                                  <span className="prod-name">
                                    <b>{name}</b>
                                  </span>
                                  <span>
                                    {val.returned} / {val.sold} units
                                  </span>
                                  <span
                                    className={
                                      hasAlert
                                        ? 'text-danger font-bold'
                                        : 'text-success'
                                    }
                                  >
                                    {rate.toFixed(1)}%
                                  </span>
                                  <span className="reason-text">
                                    {hasAlert && (
                                      <AlertTriangle
                                        size={12}
                                        className="icon-alert"
                                      />
                                    )}
                                    {val.reason}
                                  </span>
                                </div>
                              );
                            },
                          )}
                        </div>
                      </div>

                      {/* Friendly business store connections */}
                      <div className="stores-status-box glass-panel">
                        <span className="lbl">
                          Simulated Store Integration Connections
                        </span>
                        <div className="store-status-list">
                          <div className="store-status-card glass-panel success">
                            <div className="store-card-info">
                              <h4>Shopify Storefront</h4>
                              <p className="sub">
                                Synced schema. Config: shopify-store
                              </p>
                            </div>
                            <span className="status-indicator success">
                              Connected
                            </span>
                          </div>

                          <div
                            className={`store-status-card glass-panel ${kpis.revenue.is_eu_syncing ? 'success' : 'danger'}`}
                          >
                            <div className="store-card-info">
                              <h4>Additional Shopify Storefront</h4>
                              <p className="sub">
                                {kpis.revenue.is_eu_syncing
                                  ? 'Sync active.'
                                  : 'API Token expired or revoked. Net revenue is stale.'}
                              </p>
                            </div>
                            {kpis.revenue.is_eu_syncing ? (
                              <span className="status-indicator success">
                                Connected
                              </span>
                            ) : (
                              <button
                                onClick={() => handleConnectCard('shopify_eu')}
                                className="reconnect-btn button-pulse"
                              >
                                Reconnect
                              </button>
                            )}
                          </div>

                          <div className="store-status-card glass-panel success">
                            <div className="store-card-info">
                              <h4>Payments Gateway</h4>
                              <p className="sub">
                                Sync active. Processing customer card refunds.
                              </p>
                            </div>
                            <span className="status-indicator success">
                              Connected
                            </span>
                          </div>
                        </div>
                      </div>
                    </div>

                    <div className="cockpit-info-banner glass-panel">
                      <Sparkles size={16} className="text-primary" />
                      <p>
                        Virtual CFO Note: One storefront is currently
                        disconnected, leaving your net sales calculations
                        incomplete. Ask the AI Co-pilot: "Fix the storefront
                        credentials" to re-authorize the sync and update the
                        business cockpit charts.
                      </p>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="dashboard-grid">
                      <div className="stores-status-box glass-panel">
                        <span className="lbl">Live Connector State</span>
                        <div className="store-status-list">
                          {connections.length === 0 ? (
                            <p className="sub">
                              No live connector has been returned yet. Open
                              setup for a storefront to create or inspect its
                              live authorization flow.
                            </p>
                          ) : (
                            connections.map((connection) => (
                              <div
                                key={connection.id}
                                className="store-status-card glass-panel"
                              >
                                <div className="store-card-info">
                                  <h4>{connectorDisplayName(connection.id)}</h4>
                                  <p className="sub">
                                    {connection.service} · {connection.schema}
                                  </p>
                                </div>
                                <span
                                  className={`status-indicator ${
                                    connection.status.sync_state === 'SYNCING'
                                      ? 'info'
                                      : connection.status.setup_state ===
                                          'FAILED'
                                        ? 'danger'
                                        : connection.status.update_state ===
                                            'WARNING'
                                          ? 'warning'
                                          : 'success'
                                  }`}
                                >
                                  {connection.status.setup_state === 'FAILED'
                                    ? 'Failed'
                                    : connection.status.sync_state === 'SYNCING'
                                      ? 'Syncing'
                                      : connection.status.update_state}
                                </span>
                              </div>
                            ))
                          )}
                        </div>
                      </div>

                      <div className="metrics-box glass-panel">
                        <span className="lbl">Live Setup Tests</span>
                        <div className="test-list">
                          {connections.flatMap((connection) =>
                            connection.status.setup_tests.map((test, idx) => (
                              <div
                                key={`${connection.id}-${idx}`}
                                className="test-row glass-panel"
                              >
                                {test.status === 'SUCCESS' ? (
                                  <CheckCircle2
                                    size={16}
                                    className="text-success"
                                  />
                                ) : (
                                  <XCircle size={16} className="text-danger" />
                                )}
                                <div className="test-info">
                                  <span>
                                    <b>{connectorDisplayName(connection.id)}</b>
                                  </span>
                                  <span className="sub">
                                    {test.name}: {test.message}
                                  </span>
                                </div>
                              </div>
                            )),
                          )}
                          {connections.every(
                            (connection) =>
                              connection.status.setup_tests.length === 0,
                          ) && (
                            <p className="sub">
                              Setup test results will appear after a live
                              connector is created or inspected.
                            </p>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="cockpit-info-banner glass-panel">
                      <Sparkles size={16} className="text-primary" />
                      <p>
                        Live Mode Note: this view only shows connector health,
                        authorization, setup tests, and sync state returned by
                        the live backend.
                      </p>
                    </div>
                  </>
                )}
              </div>
            ) : (
              /* ==========================================
               TAB 2: TECHNICAL DATA PIPELINE VIEW
               ========================================== */
              <div className="pipeline-container">
                {/* Technical Node Graph */}
                <div className="pipeline-flow">
                  {/* Column 1: Sources */}
                  <div className="pipeline-col sources-col">
                    <h3>Data Sources</h3>
                    <div className="connector-list">
                      {connections.length === 0 && !isSimulationMode
                        ? ownedStores.map((store) => {
                            const storeState =
                              resolveStoreConnectionState(store);
                            return (
                              <div
                                key={store.id}
                                className="connector-card glass-panel"
                              >
                                <div className="card-top">
                                  <span className="connector-name">
                                    {store.name}
                                  </span>
                                  <span
                                    className={`status-indicator ${storeState.statusClass}`}
                                  >
                                    {storeState.statusLabel}
                                  </span>
                                </div>
                                <div className="card-details">
                                  <span>
                                    Service: <b>{store.service}</b>
                                  </span>
                                  <span>
                                    Store: <code>{store.shop_domain}</code>
                                  </span>
                                </div>
                                <button
                                  onClick={() =>
                                    handleConnectCard(store.connection_id)
                                  }
                                  className="primary-btn store-action"
                                >
                                  {storeState.actionLabel}
                                </button>
                              </div>
                            );
                          })
                        : connections.map((c) => {
                            const isSelected = selectedConnectorId === c.id;
                            const isSyncing = c.status.sync_state === 'SYNCING';
                            const hasFailed =
                              c.status.setup_state === 'FAILED' ||
                              c.status.update_state === 'FAILED';
                            const hasWarning =
                              c.status.update_state === 'WARNING';

                            let statusClass = 'success';
                            if (isSyncing) statusClass = 'info';
                            else if (hasFailed) statusClass = 'danger';
                            else if (hasWarning) statusClass = 'warning';

                            return (
                              <div
                                key={c.id}
                                onClick={() => setSelectedConnectorId(c.id)}
                                className={`connector-card glass-panel ${isSelected ? 'active' : ''}`}
                              >
                                <div className="card-top">
                                  <span className="connector-name">
                                    {connectorDisplayName(c.id)}
                                  </span>
                                  <span
                                    className={`status-indicator ${statusClass}`}
                                  >
                                    {c.status.sync_state === 'SYNCING'
                                      ? 'Syncing'
                                      : hasFailed
                                        ? 'Failed'
                                        : hasWarning
                                          ? 'Warn'
                                          : isSimulationMode
                                            ? 'Active'
                                            : c.status.update_state}
                                  </span>
                                </div>
                                <div className="card-details">
                                  <span>
                                    Service: <b>{c.service}</b>
                                  </span>
                                  <span>
                                    Schema: <code>{c.schema}</code>
                                  </span>
                                </div>
                              </div>
                            );
                          })}
                    </div>
                  </div>

                  {/* Column 2: Connectors flow lines */}
                  <div className="pipeline-col-spacer">
                    <div className="flow-connector">
                      <div
                        className={`flow-line ${connections.some((c) => c.status.sync_state === 'SYNCING') ? 'syncing' : ''}`}
                      ></div>
                    </div>
                  </div>

                  {/* Column 3: Fivetran central hub */}
                  <div className="pipeline-col hub-col">
                    <div className="fivetran-hub glass-panel">
                      <div className="hub-core">
                        <Sparkles className="hub-glow-icon" />
                        <span>FIVETRAN</span>
                      </div>
                      <p>MCP ORCHESTRATION</p>
                    </div>
                  </div>

                  {isSimulationMode ? (
                    <>
                      {/* Column 4: Warehouse flow lines */}
                      <div className="pipeline-col-spacer">
                        <div className="flow-connector">
                          <div
                            className={`flow-line ${connections.some((c) => c.status.sync_state === 'SYNCING') ? 'syncing' : ''}`}
                          ></div>
                        </div>
                      </div>

                      {/* Column 5: Simulated Destination Warehouse & dbt Transforms */}
                      <div className="pipeline-col destination-col">
                        <h3>Simulated Warehouse & dbt</h3>
                        <div className="destination-card glass-panel">
                          <div className="card-top">
                            <Database className="dw-icon" />
                            <span className="dw-title">Warehouse Sandbox</span>
                          </div>
                          <div className="dw-details">
                            <div className="dw-detail-row">
                              <span>Schema Target:</span>{' '}
                              <code>analytics_db</code>
                            </div>
                            <div className="dw-detail-row">
                              <span>dbt transformations:</span>
                              <div className="synced-tables">
                                <span className="table-badge">
                                  fact_net_revenue
                                </span>
                                <span className="table-badge">
                                  fact_return_rates
                                </span>
                              </div>
                            </div>
                          </div>
                        </div>

                        <h3 className="mt-4">Simulated dbt Quickstarts</h3>
                        <div className="quickstart-list">
                          {Object.entries(quickstarts).map(
                            ([connId, status]) => (
                              <div
                                key={connId}
                                className="quickstart-card glass-panel"
                              >
                                <div className="card-top">
                                  <span>{connectorDisplayName(connId)}</span>
                                  <span
                                    className={`status-indicator ${status === 'PROVISIONED' ? 'success' : 'info'}`}
                                  >
                                    {status === 'PROVISIONED'
                                      ? 'Deployed'
                                      : provisioningQuickstart &&
                                          onboardingTarget === connId
                                        ? 'Deploying...'
                                        : 'Pending'}
                                  </span>
                                </div>
                              </div>
                            ),
                          )}
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="pipeline-col destination-col">
                      <h3>Live Authorization</h3>
                      <div className="destination-card glass-panel">
                        <div className="card-top">
                          <ShieldCheck className="dw-icon" />
                          <span className="dw-title">Connector setup</span>
                        </div>
                        <div className="dw-details">
                          <div className="dw-detail-row">
                            <span>Mode:</span> <b>Live backend</b>
                          </div>
                          <div className="dw-detail-row">
                            <span>Connectors returned:</span>{' '}
                            <b>{connections.length}</b>
                          </div>
                          <div className="dw-detail-row">
                            <span>Credentials:</span>{' '}
                            <b>
                              {hasCredentials
                                ? 'Configured locally'
                                : 'Required'}
                            </b>
                          </div>
                        </div>
                      </div>

                      <h3 className="mt-4">Storefront Setup</h3>
                      <div className="quickstart-list">
                        {ownedStores.map((store) => (
                          <div
                            key={store.id}
                            className="quickstart-card glass-panel"
                          >
                            <div className="card-top">
                              <span>{store.name}</span>
                              <button
                                onClick={() =>
                                  handleConnectCard(store.connection_id)
                                }
                                className="primary-btn store-action"
                              >
                                Open setup
                              </button>
                            </div>
                            <span className="sub">{store.shop_domain}</span>
                          </div>
                        ))}
                        {ownedStores.length === 0 && (
                          <p className="sub">
                            Create a workspace to add a storefront.
                          </p>
                        )}
                      </div>
                    </div>
                  )}
                </div>

                {/* Selected connector detail pane */}
                {selectedConnector ? (
                  <div className="detail-pane glass-panel">
                    <div className="detail-header">
                      <div>
                        <h3>
                          Connector details:{' '}
                          {connectorDisplayName(selectedConnector.id)}
                        </h3>
                        <p className="sub">
                          Fivetran Schema Name: {selectedConnector.schema}
                        </p>
                      </div>
                      <div className="detail-actions">
                        <button
                          onClick={() => triggerSync(selectedConnector.id)}
                          disabled={
                            selectedConnector.status.sync_state === 'SYNCING'
                          }
                          className="primary-btn"
                        >
                          <Play size={12} /> Sync Now
                        </button>
                      </div>
                    </div>

                    <div className="detail-body">
                      <div className="detail-grid">
                        <div>
                          <span className="lbl">Status Settings</span>
                          <div className="kv-list">
                            <div className="kv-row">
                              <span>Sync Frequency:</span>{' '}
                              <b>{selectedConnector.sync_frequency} minutes</b>
                            </div>
                            <div className="kv-row">
                              <span>Setup Health:</span>
                              <span
                                className={
                                  selectedConnector.status.setup_state ===
                                  'FAILED'
                                    ? 'text-danger'
                                    : 'text-success'
                                }
                              >
                                <b>{selectedConnector.status.setup_state}</b>
                              </span>
                            </div>
                            <div className="kv-row">
                              <span>Last Sync Status:</span>
                              <span
                                className={
                                  selectedConnector.status.update_state ===
                                  'SUCCESS'
                                    ? 'text-success'
                                    : selectedConnector.status.update_state ===
                                        'WARNING'
                                      ? 'text-warning'
                                      : 'text-danger'
                                }
                              >
                                <b>{selectedConnector.status.update_state}</b>
                              </span>
                            </div>
                          </div>
                        </div>

                        <div>
                          <span className="lbl">Configuration parameters</span>
                          <div className="kv-list">
                            {Object.entries(selectedConnector.config).map(
                              ([k, v]) => (
                                <div className="kv-row" key={k}>
                                  <span>{k}:</span> <code>{String(v)}</code>
                                </div>
                              ),
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Setup test list if failed */}
                      {selectedConnector.status.setup_tests &&
                        selectedConnector.status.setup_tests.length > 0 && (
                          <div className="tests-section">
                            <span className="lbl">
                              Fivetran Connection Setup Tests
                            </span>
                            <div className="test-list">
                              {selectedConnector.status.setup_tests.map(
                                (t, idx) => (
                                  <div
                                    key={idx}
                                    className="test-row glass-panel"
                                  >
                                    {t.status === 'SUCCESS' ? (
                                      <CheckCircle2
                                        size={16}
                                        className="text-success"
                                      />
                                    ) : (
                                      <XCircle
                                        size={16}
                                        className="text-danger"
                                      />
                                    )}
                                    <div className="test-info">
                                      <span>
                                        <b>{t.name}</b>
                                      </span>
                                      <span className="sub">{t.message}</span>
                                    </div>
                                  </div>
                                ),
                              )}
                            </div>
                          </div>
                        )}

                      {/* Schema Drift details for the selected simulated Shopify connection */}
                      {isSimulationMode &&
                        selectedConnector.id === 'shopify_us' && (
                          <div className="drift-section">
                            <span className="lbl">
                              Shopify Schema Config & Drift Warning
                            </span>
                            <div className="schema-view glass-panel">
                              <div className="schema-table-header">
                                <span>
                                  Table: <b>customers</b>
                                </span>
                                <span className="badge warning">
                                  3 columns unmapped
                                </span>
                              </div>
                              <div className="schema-columns-list">
                                <div className="col-row header">
                                  <span>Column Name</span>
                                  <span>Sync Status</span>
                                  <span>Source Description</span>
                                </div>

                                <div className="col-row">
                                  <span>id</span>
                                  <span className="text-success">
                                    Active Sync
                                  </span>
                                  <span className="sub">
                                    Customer primary key
                                  </span>
                                </div>
                                <div className="col-row">
                                  <span>email</span>
                                  <span className="text-success">
                                    Active Sync
                                  </span>
                                  <span className="sub">Contact email</span>
                                </div>

                                {/* Disabled columns representing drift */}
                                <div className="col-row warning">
                                  <span>phone_number</span>
                                  <span className="text-warning">
                                    Disabled (Drift)
                                  </span>
                                  <span className="sub">
                                    New column detected in source Shopify API
                                  </span>
                                </div>
                                <div className="col-row warning">
                                  <span>loyalty_tier</span>
                                  <span className="text-warning">
                                    Disabled (Drift)
                                  </span>
                                  <span className="sub">
                                    New column: Customer loyalty tier level
                                  </span>
                                </div>
                                <div className="col-row warning">
                                  <span>sizing_feedback</span>
                                  <span className="text-warning">
                                    Disabled (Drift)
                                  </span>
                                  <span className="sub">
                                    New column: Customer sizing feedback details
                                  </span>
                                </div>
                              </div>
                              <div className="schema-footer">
                                <p className="sub text-warning">
                                  💡 Command the agent:{' '}
                                  <i>"Enable the new Shopify schema columns"</i>{' '}
                                  to add these columns to the sync
                                  configuration.
                                </p>
                              </div>
                            </div>
                          </div>
                        )}
                    </div>
                  </div>
                ) : (
                  <div className="detail-pane empty glass-panel">
                    <HelpCircle size={32} className="text-muted" />
                    <p>
                      Select a connector from the pipeline map to inspect raw
                      connection details, schema drift configs, and setup log
                      runs.
                    </p>
                  </div>
                )}

                {/* Sync Activity log feed */}
                <div className="logs-panel glass-panel">
                  <div className="logs-header">
                    <h3>Fivetran Sync Logs</h3>
                  </div>
                  <div className="logs-list">
                    {logs.map((l, idx) => (
                      <div key={idx} className="log-row">
                        <span className="log-time">
                          {l.timestamp
                            ? new Date(l.timestamp).toLocaleTimeString()
                            : 'Recent'}
                        </span>
                        <span className="log-conn">
                          [{connectorDisplayName(l.connector_id)}]
                        </span>
                        <span className="log-msg">{l.message}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </section>

          {/* Right Pane - Chat */}
          <section className="chat-pane glass-panel">
            <div className="pane-header">
              <div>
                <h2>Flowgent Chat</h2>
                <div className="chat-context-line">
                  <span>{activeTenant?.id || activeTenantId}</span>
                  <span>{chatSessionId || 'new session'}</span>
                </div>
              </div>
              <span className="status-indicator success">Gemini Active</span>
            </div>

            <div className="chat-area">
              {messages.length === 0 ? (
                <div className="chat-empty">
                  <Sparkles className="chat-welcome-icon" />
                  <h3>Chat with Flonetic</h3>
                  <p>
                    {isSimulationMode
                      ? 'Interact with simulated data pipelines and product analytics using natural language.'
                      : 'Inspect live connector setup, authorization state, and sync health using natural language.'}
                  </p>

                  <span className="suggestion-title">Suggested Prompts:</span>
                  <div className="suggestions-list">
                    {isSimulationMode ? (
                      <>
                        <button
                          onClick={() =>
                            sendSuggestion(
                              'Check net revenue across all storefronts',
                            )
                          }
                          className="suggestion-chip"
                        >
                          Check net revenue
                        </button>
                        <button
                          onClick={() =>
                            sendSuggestion(
                              'Which products are losing us money due to returns?',
                            )
                          }
                          className="suggestion-chip"
                        >
                          Audit return rate cadence
                        </button>
                        <button
                          onClick={() =>
                            sendSuggestion(
                              'Fix the storefront pipeline credentials',
                            )
                          }
                          className="suggestion-chip"
                        >
                          Fix storefront credentials
                        </button>
                        <button
                          onClick={() =>
                            sendSuggestion(
                              'Enable the new Shopify schema columns',
                            )
                          }
                          className="suggestion-chip"
                        >
                          Enable Shopify schema columns
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          onClick={() =>
                            sendSuggestion('Inspect live connector setup state')
                          }
                          className="suggestion-chip"
                        >
                          Inspect setup state
                        </button>
                        <button
                          onClick={() =>
                            sendSuggestion('Show failed or warning setup tests')
                          }
                          className="suggestion-chip"
                        >
                          Check setup tests
                        </button>
                        <button
                          onClick={() =>
                            sendSuggestion(
                              'Open setup for my storefront connector',
                            )
                          }
                          className="suggestion-chip"
                        >
                          Open storefront setup
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ) : (
                <div className="messages-list">
                  {messages.map((m, idx) => (
                    <div key={idx} className={`chat-row ${m.role}`}>
                      <div className={`chat-bubble ${m.role}`}>{m.content}</div>

                      {/* Thought trace JSON-RPC visualization */}
                      {m.role === 'assistant' &&
                        m.trace &&
                        m.trace.length > 0 && (
                          <div className="trace-section glass-panel">
                            <button
                              onClick={() =>
                                setExpandedTraceIndex(
                                  expandedTraceIndex === idx ? null : idx,
                                )
                              }
                              className="trace-header-btn"
                            >
                              <Terminal size={12} />
                              <span>
                                AI thought trace ({m.trace.length} tool calls)
                              </span>
                              {expandedTraceIndex === idx ? (
                                <ChevronUp size={12} />
                              ) : (
                                <ChevronDown size={12} />
                              )}
                            </button>

                            {expandedTraceIndex === idx && (
                              <div className="trace-details">
                                {m.trace.map((t, tIdx) => (
                                  <div key={tIdx} className="trace-call-row">
                                    <div className="trace-call-header">
                                      <span className="trace-tool-name">
                                        mcp::fivetran::{t.tool}()
                                      </span>
                                      <span
                                        className={`trace-status ${t.status}`}
                                      >
                                        {t.status}
                                      </span>
                                    </div>
                                    <div className="trace-call-body">
                                      <p className="trace-sub">Arguments:</p>
                                      <pre>
                                        {JSON.stringify(t.arguments, null, 2)}
                                      </pre>
                                      {t.status === 'success' && t.result && (
                                        <>
                                          <p className="trace-sub">
                                            Result Data:
                                          </p>
                                          <pre className="result-data">
                                            {JSON.stringify(t.result, null, 2)}
                                          </pre>
                                        </>
                                      )}
                                      {t.status === 'error' && (
                                        <p className="trace-err">
                                          Error: {t.error}
                                        </p>
                                      )}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                    </div>
                  ))}

                  {chatLoading && (
                    <div className="chat-row assistant">
                      <div className="chat-bubble model loading">
                        <div className="loading-dots">
                          <span></span>
                          <span></span>
                          <span></span>
                        </div>
                      </div>
                    </div>
                  )}
                  <div ref={chatEndRef} />
                </div>
              )}
            </div>

            {/* Chat input */}
            <form onSubmit={handleChatSubmit} className="chat-input-form">
              <input
                type="text"
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="Ask about revenue, product return rates, or connection config..."
                className="chat-input glass-panel"
                disabled={chatLoading}
              />
              <button
                type="submit"
                disabled={chatLoading || !chatInput.trim()}
                className="primary-btn submit-btn"
              >
                <Send size={16} />
              </button>
            </form>
          </section>
        </main>
      )}

      {/* Settings Modal */}
      {settingsOpen && (
        <div className="modal-overlay">
          <div className="modal-content glass-panel">
            <div className="modal-header">
              <h2>Settings & Credentials</h2>
              <button
                onClick={() => setSettingsOpen(false)}
                className="icon-btn-text"
              >
                Close
              </button>
            </div>

            <form onSubmit={saveSettings} className="settings-form">
              <div className="form-group">
                <label>Gemini API Key</label>
                <input
                  type="password"
                  value={geminiKey}
                  onChange={(e) => setGeminiKey(e.target.value)}
                  placeholder="API Key (environment variable overrides)"
                  className="form-input glass-panel"
                />
              </div>

              <div className="form-group">
                <label>Fivetran API Key</label>
                <input
                  type="text"
                  value={fivetranKey}
                  onChange={(e) => setFivetranKey(e.target.value)}
                  placeholder="Fivetran API User Key"
                  className="form-input glass-panel"
                />
              </div>

              <div className="form-group">
                <label>Fivetran API Secret</label>
                <input
                  type="password"
                  value={fivetranSecret}
                  onChange={(e) => setFivetranSecret(e.target.value)}
                  placeholder="Fivetran API User Secret"
                  className="form-input glass-panel"
                />
              </div>

              <div className="form-actions">
                <button
                  type="button"
                  onClick={() => setSettingsOpen(false)}
                  className="sec-btn"
                >
                  Cancel
                </button>
                <button type="submit" className="primary-btn button-pulse">
                  Save Settings
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Fivetran Connect Card Onboarding Modal */}
      {onboardingOpen && (
        <div className="modal-overlay">
          <div className="modal-content connect-card-modal glass-panel">
            <div className="modal-header">
              <h2>Secure Connection via Fivetran</h2>
            </div>

            <div className="connect-card-body">
              {onboardingLoading ? (
                <div className="connect-card-loading">
                  <RefreshCw size={18} className="spin" />
                  <div>
                    <strong>Preparing Shopify setup</strong>
                    <p>
                      Flonetic is checking the live Fivetran destination and
                      source prerequisites before opening authorization.
                    </p>
                  </div>
                </div>
              ) : onboardingError ? (
                <div className="connect-card-error">
                  <AlertTriangle size={18} />
                  <div>
                    <strong>Shopify authorization did not start</strong>
                    <p>
                      Flonetic could not prepare the live Fivetran data
                      destination or destination group required before Shopify
                      authorization can open. Shopify is not connected or
                      authorized yet.
                    </p>
                    <div className="connect-card-error-detail">
                      {onboardingError}
                    </div>
                    <ul className="connect-card-next-steps">
                      <li>
                        Check that the live Fivetran API credentials are
                        correct.
                      </li>
                      <li>
                        Ensure the Fivetran account can access or create
                        destination groups.
                      </li>
                      <li>
                        Retry setup after the destination prerequisite is fixed.
                      </li>
                    </ul>
                  </div>
                </div>
              ) : (
                <p>
                  Please authorize Flonetic to access your{' '}
                  {onboardingSourceLabel} data. We do not store your
                  credentials.
                </p>
              )}

              {onboardingError ? (
                <div className="connect-card-actions">
                  <button
                    onClick={() =>
                      onboardingTarget && handleConnectCard(onboardingTarget)
                    }
                    className="primary-btn"
                    disabled={onboardingLoading || !onboardingTarget}
                  >
                    <RefreshCw size={14} />
                    Retry setup
                  </button>
                  <button onClick={closeOnboarding} className="sec-btn">
                    Close
                  </button>
                </div>
              ) : !onboardingLoading ? (
                <div className="iframe-mock">
                  <div className="iframe-header">
                    <ShieldCheck size={16} className="text-success" />
                    <span>
                      {connectCardUrl || 'https://fivetran.com/connect-card'}
                    </span>
                  </div>
                  <div className="iframe-content">
                    <Database size={48} className="hub-glow-icon mb-4" />
                    <h3>Authorize {onboardingSourceLabel}</h3>
                    {connectCardUrl && (
                      <a
                        href={connectCardUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="connect-card-link"
                      >
                        Open secure card
                      </a>
                    )}
                    <button
                      onClick={finishOnboarding}
                      className="primary-btn button-pulse mt-4"
                      disabled={onboardingLoading || !connectCardUrl}
                    >
                      {isSimulationMode
                        ? 'Simulate: Grant Access'
                        : 'I completed authorization'}
                    </button>
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
