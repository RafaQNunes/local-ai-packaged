(function () {
  "use strict";

  const THEME_STORAGE_KEY = "myhub.theme";
  const INTERVAL_STORAGE_KEY = "myhub.refreshInterval";
  const DEFAULT_REFRESH_SECONDS = 30;
  const VALID_INTERVALS = new Set([0, 15, 30, 60]);
  const DEFAULT_PROJECT_NAME = "localai";

  const ICONS = {
    chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>',
    workflow:
      '<circle cx="5" cy="6" r="2"></circle><circle cx="19" cy="6" r="2"></circle><circle cx="12" cy="18" r="2"></circle><path d="M7 6h10M6.5 7.5 11 16.5M17.5 7.5 13 16.5"></path>',
    flow: '<rect x="3" y="4" width="6" height="6" rx="1"></rect><rect x="15" y="14" width="6" height="6" rx="1"></rect><path d="M9 7h3a2 2 0 0 1 2 2v6a2 2 0 0 0 2 2"></path>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"></rect><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"></path>',
    database:
      '<ellipse cx="12" cy="5" rx="8" ry="3"></ellipse><path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5"></path><path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3"></path>',
    layers:
      '<polygon points="12 2 2 7 12 12 22 7 12 2"></polygon><polyline points="2 17 12 22 22 17"></polyline><polyline points="2 12 12 17 22 12"></polyline>',
    graph:
      '<circle cx="6" cy="6" r="2.5"></circle><circle cx="18" cy="6" r="2.5"></circle><circle cx="12" cy="18" r="2.5"></circle><path d="M8.5 6h7M7.2 8.2l3.6 7.6M16.8 8.2l-3.6 7.6"></path>',
    search:
      '<circle cx="11" cy="11" r="7"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line>',
    activity:
      '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"></polyline>',
    gateway:
      '<rect x="3" y="3" width="6" height="6" rx="1"></rect><rect x="15" y="3" width="6" height="6" rx="1"></rect><rect x="9" y="15" width="6" height="6" rx="1"></rect><path d="M6 9v2a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V9M12 13v2"></path>',
    image:
      '<rect x="3" y="3" width="18" height="18" rx="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline>',
  };

  const SERVICE_SECTIONS = [
    {
      id: "ai-agents",
      title: "AI & Agents",
      services: [
        {
          id: "open-webui",
          name: "Open WebUI",
          configKey: "webui",
          controlGroup: "open-webui",
          containers: ["open-webui"],
          localUrl: "http://localhost:8080",
          internalDns: "http://open-webui:8080",
          description: "Chat interface for local Ollama models and Bifrost gateway.",
          impactNote: "Nothing depends on it",
          icon: "chat",
        },
        {
          id: "n8n",
          name: "n8n",
          configKey: "n8n",
          controlGroup: "n8n",
          containers: ["n8n"],
          localUrl: "http://localhost:5678",
          probePath: "/healthz",
          internalDns: "http://n8n:5678",
          description: "Workflow automation and AI agent orchestration.",
          impactNote: "Webhooks & crons pause",
          icon: "workflow",
        },
        {
          id: "langflow",
          name: "Langflow",
          configKey: "langflow",
          controlGroup: "langflow",
          containers: ["langflow"],
          localUrl: "http://localhost:7860",
          internalDns: "http://langflow:7860",
          description: "Visual low-code RAG and multi-agent flow builder.",
          impactNote: "Nothing depends on it",
          icon: "flow",
        },
        {
          id: "comfyui",
          name: "ComfyUI",
          configKey: "comfyui",
          controlGroup: "comfyui",
          containers: ["comfyui"],
          localUrl: "http://localhost:8188",
          probeUrl: "http://localhost:8188/system_stats",
          internalDns: "http://comfyui:8188",
          description: "Node-based image, video, and audio generation UI (GPU/CPU profiles).",
          impactNote: "Optional (stopped by default)",
          icon: "image",
          onlineNote: "Commented in Caddyfile by default (no built-in auth).",
          defaultCommentedInCaddy: true,
        },
        {
          id: "ollama",
          name: "Ollama API",
          configKey: "ollama",
          controlGroup: null,
          coreLabel: "Core",
          containers: ["ollama"],
          localUrl: "http://localhost:11434",
          internalDns: "http://ollama:11434",
          description: "Local LLM & embedding inference endpoint.",
          icon: "cpu",
          onlineNote: "Commented in Caddyfile by default (no built-in auth).",
          defaultCommentedInCaddy: true,
        },
        {
          id: "bifrost",
          name: "Bifrost AI Gateway",
          configKey: "bifrost",
          controlGroup: null,
          coreLabel: "Core",
          containers: ["bifrost"],
          localUrl: "http://localhost:4000",
          probeUrl: "http://localhost:4000/health",
          internalDns: "http://bifrost:4000/v1",
          description: "High-performance Go AI gateway, virtual keys, and OTel tracing.",
          icon: "gateway",
          onlineNote: "Commented in Caddyfile by default (enable only with Bifrost dashboard auth).",
          defaultCommentedInCaddy: true,
        },
      ],
    },
    {
      id: "data-search",
      title: "Data & Search",
      services: [
        {
          id: "supabase",
          name: "Supabase Studio & Extras",
          configKey: "supabase",
          controlGroup: "supabase-extras",
          containers: [
            "supabase-studio",
            "supabase-meta",
            "realtime-dev.supabase-realtime",
            "supabase-storage",
            "supabase-imgproxy",
            "supabase-edge-functions",
          ],
          localUrl: "http://localhost:8000",
          internalDns: "http://kong:8000",
          description: "Studio, Storage, Realtime, Edge Functions, Meta, and Imgproxy.",
          impactNote: "DB, Pooler, REST & Auth stay up",
          icon: "database",
        },
        {
          id: "supabase-core",
          name: "Supabase Core (DB + API)",
          configKey: null,
          controlGroup: null,
          coreLabel: "Protected core",
          containers: [
            "supabase-db",
            "supabase-pooler",
            "supabase-envoy",
            "supabase-rest",
            "supabase-auth",
          ],
          localUrl: null,
          displayUrlOverride: "localhost:5432 / 6543",
          internalDns: "db:5432",
          description: "Postgres 17 + pgvector, Supavisor, Envoy, PostgREST, and Auth.",
          icon: "database",
          localOnly: true,
          onlineNote: "Core database & API gateway (never stopped by controls).",
        },
        {
          id: "qdrant",
          name: "Qdrant",
          configKey: null,
          controlGroup: "qdrant",
          containers: ["qdrant"],
          localUrl: "http://localhost:6333/dashboard",
          probeUrl: "http://localhost:6333/healthz",
          internalDns: "http://qdrant:6333",
          description: "High-performance vector database dashboard and API.",
          impactNote: "Nothing depends on it",
          icon: "layers",
          localOnly: true,
          onlineNote: "Local-only service (not routed through Caddy).",
        },
        {
          id: "neo4j",
          name: "Neo4j Browser",
          configKey: "neo4j",
          controlGroup: "neo4j",
          containers: ["{project}-neo4j-1"],
          localUrl: "http://localhost:7474",
          internalDns: "http://neo4j:7474",
          description: "Knowledge graph browser for GraphRAG and LightRAG.",
          impactNote: "Nothing depends on it",
          icon: "graph",
        },
        {
          id: "searxng",
          name: "SearXNG",
          configKey: "searxng",
          controlGroup: null,
          coreLabel: "Core",
          containers: ["searxng", "redis"],
          localUrl: "http://localhost:8081",
          internalDns: "http://searxng:8080",
          description: "Privacy-respecting metasearch engine backed by shared Redis.",
          icon: "search",
          onlineNote: "Commented in Caddyfile by default (no built-in auth).",
          defaultCommentedInCaddy: true,
        },
      ],
    },
    {
      id: "observability-storage",
      title: "Observability & Storage",
      services: [
        {
          id: "langfuse",
          name: "Langfuse (+MinIO)",
          configKey: "langfuse",
          controlGroup: "langfuse",
          containers: [
            "langfuse-web",
            "langfuse-worker",
            "langfuse-postgres",
            "langfuse-clickhouse",
            "langfuse-minio",
          ],
          localUrl: "http://localhost:3000",
          internalDns: "http://langfuse-web:3000",
          description: "LLM tracing, prompt management, ClickHouse, Postgres, and MinIO.",
          impactNote: "MinIO console: localhost:9011 · Redis stays up",
          icon: "activity",
        },
      ],
    },
  ];

  const INTERNAL_DNS_ITEMS = [
    { label: "Ollama", value: "http://ollama:11434" },
    { label: "Bifrost Gateway (OpenAI API)", value: "http://bifrost:4000/v1" },
    { label: "ComfyUI API", value: "http://comfyui:8188" },
    { label: "n8n", value: "http://n8n:5678" },
    { label: "Qdrant", value: "http://qdrant:6333" },
    { label: "Kong (Supabase)", value: "http://kong:8000" },
    { label: "Langfuse Web", value: "http://langfuse-web:3000" },
    { label: "Supabase Postgres", value: "db:5432" },
    { label: "MinIO S3 (Console :9011)", value: "http://minio:9000" },
  ];

  const PUBLIC_CONFIG_KEYS = [
    "dashboard",
    "n8n",
    "webui",
    "langflow",
    "langfuse",
    "supabase",
    "neo4j",
    "ollama",
    "searxng",
    "bifrost",
    "comfyui",
  ];

  function loadSavedTheme() {
    try {
      const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "light" || saved === "dark") {
        return saved;
      }
    } catch (_error) {
      // Ignore storage failures.
    }
    return "dark";
  }

  function loadSavedInterval() {
    try {
      const raw = window.localStorage.getItem(INTERVAL_STORAGE_KEY);
      if (raw !== null) {
        const parsed = Number(raw);
        if (VALID_INTERVALS.has(parsed)) {
          return parsed;
        }
      }
    } catch (_error) {
      // Ignore storage failures.
    }
    return DEFAULT_REFRESH_SECONDS;
  }

  const state = {
    mode: "local",
    theme: loadSavedTheme(),
    config: {},
    configSource: "default",
    filter: "",
    statuses: new Map(),
    checking: false,
    controlAvailable: false,
    controlState: null,
    metrics: null,
    controlBusy: false,
    controlBusyTarget: null,
    refreshInterval: loadSavedInterval(),
    refreshLeft: 0,
    lastRefreshAt: null,
    metricsFailed: false,
    metricsBackoff: 0,
  };

  let toastTimer = null;
  let tickTimer = null;
  let metricsInFlight = false;

  function getProjectName() {
    if (
      state.config &&
      typeof state.config.project_name === "string" &&
      state.config.project_name.trim()
    ) {
      return state.config.project_name.trim();
    }
    if (
      state.metrics &&
      typeof state.metrics.project === "string" &&
      state.metrics.project.trim()
    ) {
      return state.metrics.project.trim();
    }
    return DEFAULT_PROJECT_NAME;
  }

  function resolveServiceContainers(service) {
    if (!Array.isArray(service.containers)) {
      return [];
    }
    const projectName = getProjectName();
    return service.containers.map((name) => name.replace("{project}", projectName));
  }

  function applyProjectName() {
    const projectName = getProjectName();
    document.title = "MyHub · " + projectName + " Dashboard";
    const brandEl = document.getElementById("brand-project-name");
    if (brandEl) {
      brandEl.textContent = projectName;
    }
    const footerEl = document.getElementById("footer-project-name");
    if (footerEl) {
      footerEl.textContent = projectName;
    }
  }

  function buildQuickCommands() {
    const projectName = getProjectName();
    const activeProfile =
      (state.config && typeof state.config.stack_profile === "string" && state.config.stack_profile.trim()) ||
      (state.metrics && typeof state.metrics.detected_profile === "string" && state.metrics.detected_profile !== "none"
        ? state.metrics.detected_profile
        : "<profile>");

    return [
      { label: "Preflight check (read-only)", value: "python start_services.py --check" },
      { label: "Start stack (uses .env STACK_PROFILE)", value: "python start_services.py" },
      { label: "Optional services status", value: "python manage_services.py status" },
      { label: "Live resource metrics (CLI)", value: "python manage_services.py metrics" },
      { label: "Stop optional group (e.g. supabase-extras)", value: "python manage_services.py stop supabase-extras" },
      { label: "Start optional group (e.g. langfuse)", value: "python manage_services.py start langfuse" },
      { label: "Reapply saved desired state", value: "python manage_services.py sync --apply-desired" },
      { label: "Upgrade images & restart", value: "python start_services.py --upgrade" },
      {
        label: "Stop stack (private)",
        value:
          "docker compose -p " +
          projectName +
          " -f docker-compose.yml -f docker-compose.override.private.yml --profile " +
          activeProfile +
          " down --remove-orphans",
      },
    ];
  }

  function applyTheme() {
    const root = document.documentElement;
    if (state.theme === "light") {
      root.setAttribute("data-theme", "light");
    } else {
      root.removeAttribute("data-theme");
    }
    const btn = document.getElementById("theme-toggle-btn");
    if (btn) {
      btn.textContent = state.theme === "light" ? "☾ Dark" : "☀ Light";
      btn.setAttribute(
        "aria-label",
        state.theme === "light" ? "Switch to dark theme" : "Switch to light theme"
      );
    }
  }

  function toggleTheme() {
    state.theme = state.theme === "light" ? "dark" : "light";
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, state.theme);
    } catch (_error) {
      // Ignore storage failures.
    }
    applyTheme();
  }

  function formatBytes(bytes) {
    if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) {
      return "—";
    }
    const mib = bytes / (1024 * 1024);
    if (mib >= 1024) {
      return (mib / 1024).toFixed(2) + " GB";
    }
    return mib.toFixed(mib >= 10 ? 0 : 1) + " MB";
  }

  function isRealPublicHostname(value) {
    if (typeof value !== "string") {
      return false;
    }
    const trimmed = value.trim();
    if (!trimmed || trimmed.startsWith(":") || trimmed.includes("{$")) {
      return false;
    }
    const normalized = trimmed
      .replace(/^https?:\/\//i, "")
      .replace(/\/.*$/, "")
      .split(":")[0]
      .toLowerCase();
    return (
      normalized.length > 0 &&
      normalized !== "localhost" &&
      normalized !== "127.0.0.1" &&
      normalized !== "::1" &&
      normalized !== "[::1]"
    );
  }

  function normalizePublicUrl(hostname) {
    const trimmed = hostname.trim().replace(/\/+$/, "");
    if (/^https?:\/\//i.test(trimmed)) {
      return trimmed;
    }
    return "https://" + trimmed;
  }

  function isBrowserOnPublicHost() {
    if (window.location.protocol === "file:") {
      return false;
    }
    const host = (window.location.hostname || "").toLowerCase();
    return (
      host.length > 0 &&
      host !== "localhost" &&
      host !== "127.0.0.1" &&
      host !== "::1" &&
      host !== "[::1]"
    );
  }

  function hasAnyPublicConfig(config) {
    return PUBLIC_CONFIG_KEYS.some((key) => isRealPublicHostname(config[key]));
  }

  async function loadConfig() {
    if (window.location.protocol === "file:") {
      state.config = {};
      state.configSource = "file:// (offline fallback)";
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 1500);
    try {
      const response = await fetch("/config.json", {
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) {
        state.config = {};
        state.configSource = "default (no /config.json)";
        return;
      }
      const data = await response.json();
      if (data && typeof data === "object") {
        state.config = data;
        state.configSource = "Caddy /config.json";
      }
    } catch (_error) {
      state.config = {};
      state.configSource = "offline fallback";
    } finally {
      window.clearTimeout(timer);
    }
  }

  function resolveServiceTarget(service) {
    if (state.mode === "local") {
      return {
        url: service.localUrl,
        probeUrl:
          service.probeUrl ||
          (service.probePath && service.localUrl
            ? service.localUrl.replace(/\/+$/, "") + service.probePath
            : service.localUrl),
        displayUrl: service.displayUrlOverride || service.localUrl || service.internalDns,
        disabled: false,
        note: null,
        badgeOverride: null,
      };
    }

    if (service.localOnly) {
      return {
        url: null,
        probeUrl: null,
        displayUrl: service.displayUrlOverride || "Local only (" + service.localUrl + ")",
        disabled: true,
        note: service.onlineNote || "Local-only service.",
        badgeOverride: "local-only",
      };
    }

    const rawHost = service.configKey ? state.config[service.configKey] : "";
    if (isRealPublicHostname(rawHost)) {
      const publicUrl = normalizePublicUrl(rawHost);
      return {
        url: publicUrl,
        probeUrl: service.probePath ? publicUrl + service.probePath : publicUrl,
        displayUrl: publicUrl,
        disabled: false,
        note: service.defaultCommentedInCaddy
          ? "Ensure its block is uncommented in Caddyfile."
          : null,
        badgeOverride: null,
      };
    }

    return {
      url: null,
      probeUrl: null,
      displayUrl: service.configKey
        ? service.configKey.toUpperCase() + "_HOSTNAME not set"
        : "Not exposed publicly",
      disabled: true,
      note:
        service.onlineNote ||
        "Configure " +
          service.configKey.toUpperCase() +
          "_HOSTNAME in .env for online access.",
      badgeOverride: "local-only",
    };
  }

  function getStatusLabel(statusKey) {
    switch (statusKey) {
      case "online":
        return "Reachable";
      case "running":
        return "Running";
      case "stopped":
        return "Stopped";
      case "partial":
        return "Partial";
      case "missing":
        return "Missing";
      case "offline":
        return "Unreachable";
      case "checking":
        return "Working…";
      case "local-only":
        return "Local only";
      default:
        return "Idle";
    }
  }

  function createSvgIcon(name) {
    const path = ICONS[name] || ICONS.layers;
    return (
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" ' +
      'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      path +
      "</svg>"
    );
  }

  function formatShortTimestamp(isoOrDate) {
    const parsed = isoOrDate instanceof Date ? isoOrDate : new Date(isoOrDate);
    if (Number.isNaN(parsed.getTime())) {
      return "";
    }
    return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }

  function updateClockText() {
    const clock = document.getElementById("refresh-clock");
    if (!clock) {
      return;
    }
    if (!state.controlAvailable || state.mode !== "local") {
      clock.hidden = true;
      return;
    }
    clock.hidden = false;
    const lastText = state.lastRefreshAt ? formatShortTimestamp(state.lastRefreshAt) : "—";
    if (state.refreshInterval === 0) {
      clock.textContent =
        (state.metricsFailed ? "stale · " : "") + "auto-refresh off · last " + lastText;
    } else if (document.hidden) {
      clock.textContent =
        (state.metricsFailed ? "stale · " : "") + "paused (tab hidden) · last " + lastText;
    } else {
      const remaining = Math.max(0, state.refreshLeft);
      const prefix = state.metricsFailed ? "stale · retry in " : "next in ";
      clock.textContent = prefix + remaining + "s · last " + lastText;
    }
  }

  function updateHeaderState() {
    const localBtn = document.getElementById("mode-local");
    const onlineBtn = document.getElementById("mode-online");
    const envBadge = document.getElementById("env-badge");
    const profileBadge = document.getElementById("profile-badge");
    const detectedBadge = document.getElementById("detected-badge");
    const syncBadge = document.getElementById("control-sync-badge");
    const sourceBadge = document.getElementById("config-source-badge");
    const intervalSelect = document.getElementById("refresh-interval");
    const batchControls = document.getElementById("batch-controls");
    const applySavedBtn = document.getElementById("control-apply-saved-btn");
    const startAllBtn = document.getElementById("control-start-all-btn");
    const stopAllBtn = document.getElementById("control-stop-all-btn");
    const syncBtn = document.getElementById("control-sync-btn");
    const toolbarHint = document.getElementById("toolbar-hint");

    localBtn.classList.toggle("is-active", state.mode === "local");
    localBtn.setAttribute("aria-pressed", String(state.mode === "local"));

    onlineBtn.classList.toggle("is-active", state.mode === "online");
    onlineBtn.setAttribute("aria-pressed", String(state.mode === "online"));

    if (state.mode === "online") {
      envBadge.textContent = "Online (Public)";
      envBadge.className = "badge badge-online";
    } else {
      envBadge.textContent = "Local (Private)";
      envBadge.className = "badge badge-neutral";
    }

    const configuredProfile =
      state.config && typeof state.config.stack_profile === "string"
        ? state.config.stack_profile.trim()
        : "";
    applyProjectName();
    if (configuredProfile) {
      profileBadge.hidden = false;
      profileBadge.textContent = "Profile: " + configuredProfile;
      const isGpu = configuredProfile === "gpu-nvidia" || configuredProfile === "gpu-amd";
      profileBadge.className = "badge " + (isGpu ? "badge-online" : "badge-subtle");
    } else if (state.configSource === "Caddy /config.json") {
      profileBadge.hidden = false;
      profileBadge.textContent = "Profile: unset (.env)";
      profileBadge.className = "badge badge-warn";
    } else {
      profileBadge.hidden = true;
    }

    const detectedProfile =
      state.metrics && typeof state.metrics.detected_profile === "string"
        ? state.metrics.detected_profile
        : "";
    const detectedService =
      state.metrics && state.metrics.detected_ollama_service
        ? state.metrics.detected_ollama_service
        : detectedProfile;

    if (detectedProfile && state.mode === "local") {
      const mismatch = Boolean(configuredProfile && configuredProfile !== detectedProfile);
      detectedBadge.hidden = false;
      detectedBadge.textContent = mismatch
        ? "Detected: " + detectedProfile + " ≠ " + configuredProfile
        : "Detected: " + detectedService + " ✓";
      detectedBadge.className = "badge " + (mismatch ? "badge-warn" : "badge-subtle");
    } else {
      detectedBadge.hidden = true;
    }

    const showLocalControl = state.controlAvailable && state.mode === "local";
    intervalSelect.hidden = !showLocalControl;
    intervalSelect.value = String(state.refreshInterval);
    batchControls.hidden = !showLocalControl;

    if (showLocalControl) {
      const groupsSource =
        (state.metrics && typeof state.metrics.in_sync === "boolean" ? state.metrics : state.controlState) || {};
      const inSync = Boolean(groupsSource.in_sync);
      syncBadge.hidden = false;
      syncBadge.textContent = inSync ? "Synced" : "Drift detected";
      syncBadge.className = "badge " + (inSync ? "badge-online" : "badge-warn");

      applySavedBtn.hidden = inSync;
      applySavedBtn.disabled = state.controlBusy;
      startAllBtn.disabled = state.controlBusy;
      stopAllBtn.disabled = state.controlBusy;
      syncBtn.disabled = state.controlBusy;
      toolbarHint.textContent =
        "· 8 controllable · protected core: db, pooler, envoy, rest, auth, redis, bifrost, caddy, stack-control, docker-socket-proxy";
    } else {
      syncBadge.hidden = true;
      toolbarHint.textContent =
        state.mode === "online"
          ? "· Online mode (read-only links)"
          : "· Private controls unavailable (offline or public mode)";
    }

    sourceBadge.textContent = "Config: " + state.configSource;
    updateClockText();
  }

  function renderMetricsSummary() {
    const panel = document.getElementById("metrics-summary");
    if (!panel) {
      return;
    }
    if (!state.metrics || state.mode !== "local") {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;

    const totals = state.metrics.totals || {};
    const running = Number(totals.running || 0);
    const total = Number(totals.total || 0);
    const memBytes = Number(totals.mem_bytes || 0);
    const hostBytes = typeof totals.host_mem_bytes === "number" ? totals.host_mem_bytes : null;
    const cpuPct = Number(totals.cpu_percent || 0);
    const ollama = state.metrics.ollama || {};

    document.getElementById("metric-running").textContent = String(running);
    document.getElementById("metric-running-sub").textContent =
      Math.max(0, total - running) + " stopped of " + total;
    const summaryEl = document.getElementById("reachability-summary");
    if (summaryEl && total > 0) {
      summaryEl.textContent = running + " / " + total + " containers running (live metrics).";
    }
    document.getElementById("metric-ram").textContent = formatBytes(memBytes);
    const ramBarPct = hostBytes && hostBytes > 0 ? Math.min(100, (memBytes / hostBytes) * 100) : 0;
    document.getElementById("metric-ram-bar").style.width = ramBarPct.toFixed(1) + "%";
    document.getElementById("metric-cpu").textContent = cpuPct.toFixed(1) + "%";

    const vramEl = document.getElementById("metric-vram");
    const vramSubEl = document.getElementById("metric-vram-sub");
    if (ollama.reachable) {
      vramEl.textContent = formatBytes(ollama.vram_bytes);
      const models = Array.isArray(ollama.models) ? ollama.models : [];
      vramSubEl.textContent =
        models.length > 0
          ? models.map((m) => m.name).join(", ")
          : "No model loaded · /api/ps";
    } else {
      vramEl.textContent = "Offline";
      vramSubEl.textContent = "Ollama /api/ps unreachable";
    }

    const comfyVramEl = document.getElementById("metric-comfyui-vram");
    const comfyVramSubEl = document.getElementById("metric-comfyui-vram-sub");
    if (comfyVramEl && comfyVramSubEl) {
      const comfy = state.metrics.comfyui || {};
      const comfyGroup = getGroupInfo("comfyui");
      if (comfyGroup && comfyGroup.status === "missing") {
        comfyVramEl.textContent = "Not active";
        comfyVramSubEl.textContent = "Absent on current profile";
      } else if (comfy.stopped) {
        comfyVramEl.textContent = "Stopped";
        comfyVramSubEl.textContent = "Start ComfyUI to poll /system_stats";
      } else if (comfy.reachable) {
        if (comfy.cpu_only) {
          comfyVramEl.textContent = "CPU mode";
          comfyVramSubEl.textContent = "No GPU VRAM reported · /system_stats";
        } else if (
          typeof comfy.vram_used_bytes === "number" &&
          typeof comfy.vram_total_bytes === "number"
        ) {
          comfyVramEl.textContent =
            formatBytes(comfy.vram_used_bytes) + " / " + formatBytes(comfy.vram_total_bytes);
          const devices = Array.isArray(comfy.devices)
            ? comfy.devices.filter((d) => d && d.type !== "cpu")
            : [];
          comfyVramSubEl.textContent =
            devices.length > 0
              ? devices.map((d) => d.name || d.type || "GPU").join(", ")
              : "via /system_stats";
        } else {
          comfyVramEl.textContent = "Online";
          comfyVramSubEl.textContent = "No VRAM reported · /system_stats";
        }
      } else {
        comfyVramEl.textContent = "Offline";
        comfyVramSubEl.textContent = "ComfyUI /system_stats unreachable";
      }
    }
  }

  function getGroupInfo(groupName) {
    if (!groupName) {
      return null;
    }
    if (state.metrics && state.metrics.groups && state.metrics.groups[groupName]) {
      return state.metrics.groups[groupName];
    }
    if (state.controlState && state.controlState.groups && state.controlState.groups[groupName]) {
      return state.controlState.groups[groupName];
    }
    return null;
  }

  function getServiceMetrics(service) {
    const serviceContainers = resolveServiceContainers(service);
    if (!state.metrics || !state.metrics.containers || serviceContainers.length === 0) {
      return null;
    }
    const containerMap = state.metrics.containers;
    let existsCount = 0;
    let liveCount = 0;
    let totalCount = serviceContainers.length;
    let memBytes = 0;
    let cpuPct = 0;
    let singleLimit = null;

    for (const cname of serviceContainers) {
      const info = containerMap[cname];
      if (info) {
        existsCount += 1;
      }
      if (info && info.running) {
        liveCount += 1;
        memBytes += Number(info.mem_bytes || 0);
        cpuPct += Number(info.cpu_percent || 0);
      }
      if (totalCount === 1 && info && typeof info.mem_limit_bytes === "number") {
        // Ignore host-level unlimited memory (> 12 GiB) for per-card bar denominator unless explicit cap.
        const hostMem = state.metrics.totals && state.metrics.totals.host_mem_bytes;
        if (!hostMem || info.mem_limit_bytes < hostMem * 0.95) {
          singleLimit = info.mem_limit_bytes;
        }
      }
    }

    const barDenom = singleLimit || 1024 * 1024 * 1024;
    const barPct = liveCount === 0 ? 0 : Math.min(100, (memBytes / barDenom) * 100);
    return {
      existsCount,
      liveCount,
      totalCount,
      memBytes,
      cpuPct,
      singleLimit,
      barPct,
    };
  }

  function renderServices() {
    const container = document.getElementById("services-container");
    const focusedToggleGroup =
      document.activeElement &&
      container.contains(document.activeElement) &&
      document.activeElement.dataset
        ? document.activeElement.dataset.toggleGroup || null
        : null;
    container.innerHTML = "";
    const query = state.filter.trim().toLowerCase();
    const showLocalControl = state.controlAvailable && state.mode === "local";
    let totalRendered = 0;

    for (const sectionDef of SERVICE_SECTIONS) {
      const visibleServices = sectionDef.services.filter((service) => {
        if (!query) {
          return true;
        }
        return (
          service.name.toLowerCase().includes(query) ||
          service.description.toLowerCase().includes(query) ||
          service.internalDns.toLowerCase().includes(query) ||
          sectionDef.title.toLowerCase().includes(query)
        );
      });

      if (visibleServices.length === 0) {
        continue;
      }

      totalRendered += visibleServices.length;

      const section = document.createElement("section");
      section.className = "service-group";

      const header = document.createElement("div");
      header.className = "service-group-header";

      const heading = document.createElement("h2");
      heading.textContent = sectionDef.title;

      const count = document.createElement("span");
      count.className = "service-group-count";
      count.textContent =
        visibleServices.length + (visibleServices.length === 1 ? " service" : " services");

      header.appendChild(heading);
      header.appendChild(count);
      section.appendChild(header);

      const grid = document.createElement("div");
      grid.className = "service-grid";

      for (const service of visibleServices) {
        const target = resolveServiceTarget(service);
        const groupInfo = getGroupInfo(service.controlGroup);
        const svcMetrics = state.mode === "local" ? getServiceMetrics(service) : null;
        const isBusyTarget =
          state.controlBusy &&
          service.controlGroup &&
          (state.controlBusyTarget === service.controlGroup || state.controlBusyTarget === "all");

        let statusKey = target.badgeOverride || state.statuses.get(service.id) || "idle";
        if (isBusyTarget) {
          statusKey = "checking";
        } else if (!target.badgeOverride && svcMetrics) {
          statusKey =
            svcMetrics.existsCount === 0
              ? "missing"
              : svcMetrics.liveCount === 0
                ? "stopped"
                : svcMetrics.liveCount < svcMetrics.totalCount
                  ? "partial"
                  : "online";
        } else if (!target.badgeOverride && groupInfo) {
          statusKey =
            groupInfo.status === "running"
              ? "online"
              : groupInfo.status === "stopped"
                ? "stopped"
                : groupInfo.status === "partial"
                  ? "partial"
                  : groupInfo.status === "missing"
                    ? "missing"
                    : statusKey;
        }

        const isCardDisabled = target.disabled || statusKey === "stopped" || statusKey === "missing";
        const card = document.createElement("article");
        card.className = "service-card" + (isCardDisabled ? " is-disabled" : "");
        card.dataset.serviceId = service.id;
        if (service.controlGroup) {
          card.dataset.groupId = service.controlGroup;
        }

        const top = document.createElement("div");
        top.className = "card-top";

        const identity = document.createElement("div");
        identity.className = "card-identity";

        const iconBox = document.createElement("div");
        iconBox.className = "card-icon";
        iconBox.innerHTML = createSvgIcon(service.icon);

        const titleWrap = document.createElement("div");
        titleWrap.className = "card-title-wrap";

        const title = document.createElement("h3");
        title.className = "card-title";
        if (!target.disabled && target.url) {
          const titleLink = document.createElement("a");
          titleLink.className = "card-title-link";
          titleLink.href = target.url;
          titleLink.target = "_blank";
          titleLink.rel = "noopener noreferrer";
          titleLink.textContent = service.name;
          title.appendChild(titleLink);
        } else {
          title.textContent = service.name;
        }

        const dns = document.createElement("p");
        dns.className = "card-dns";
        dns.textContent = service.internalDns;

        titleWrap.appendChild(title);
        titleWrap.appendChild(dns);
        identity.appendChild(iconBox);
        identity.appendChild(titleWrap);

        const chip = document.createElement("span");
        chip.className = "status-chip";
        chip.dataset.state = statusKey;

        const dot = document.createElement("span");
        dot.className = "status-dot";
        dot.setAttribute("aria-hidden", "true");

        const chipText = document.createElement("span");
        chipText.textContent = getStatusLabel(statusKey);

        chip.appendChild(dot);
        chip.appendChild(chipText);

        top.appendChild(identity);
        top.appendChild(chip);

        const desc = document.createElement("p");
        desc.className = "card-desc";
        desc.textContent = service.description;

        card.appendChild(top);
        card.appendChild(desc);

        if (svcMetrics && svcMetrics.existsCount > 0) {
          const metricsBox = document.createElement("div");
          metricsBox.className = "card-metrics";

          const metricsRow = document.createElement("div");
          metricsRow.className = "card-metrics-row";

          const ramSpan = document.createElement("span");
          ramSpan.innerHTML =
            "RAM <strong>" +
            formatBytes(svcMetrics.memBytes) +
            "</strong>" +
            (svcMetrics.singleLimit ? " / " + formatBytes(svcMetrics.singleLimit) : "");

          const cpuSpan = document.createElement("span");
          cpuSpan.innerHTML = "CPU <strong>" + svcMetrics.cpuPct.toFixed(1) + "%</strong>";

          const countSpan = document.createElement("span");
          countSpan.className = "card-metrics-count";
          countSpan.textContent =
            svcMetrics.liveCount +
            "/" +
            svcMetrics.totalCount +
            (svcMetrics.totalCount > 1 ? " containers" : " container");

          metricsRow.appendChild(ramSpan);
          metricsRow.appendChild(cpuSpan);
          metricsRow.appendChild(countSpan);

          const bar = document.createElement("div");
          bar.className = "usage-bar";
          const fill = document.createElement("i");
          fill.style.width = svcMetrics.barPct.toFixed(1) + "%";
          bar.appendChild(fill);

          metricsBox.appendChild(metricsRow);
          metricsBox.appendChild(bar);
          card.appendChild(metricsBox);
        }

        const footer = document.createElement("div");
        footer.className = "card-footer";

        const meta = document.createElement("div");
        meta.className = "card-footer-meta";

        if (!target.disabled && target.url) {
          const urlLink = document.createElement("a");
          urlLink.className = "card-url";
          urlLink.href = target.url;
          urlLink.target = "_blank";
          urlLink.rel = "noopener noreferrer";
          urlLink.textContent = target.displayUrl;
          meta.appendChild(urlLink);
        } else {
          const urlText = document.createElement("span");
          urlText.className = "card-url";
          urlText.textContent = target.displayUrl;
          meta.appendChild(urlText);
        }

        if (showLocalControl && service.controlGroup && groupInfo) {
          const savedLine = document.createElement("span");
          savedLine.className = "card-saved" + (groupInfo.in_sync ? "" : " is-drift");
          const savedWord = groupInfo.desired ? "on" : "off";
          const driftText = groupInfo.in_sync ? "" : " ≠ " + groupInfo.status;
          savedLine.textContent =
            "saved: " + savedWord + driftText + (service.impactNote ? " · " + service.impactNote : "");
          meta.appendChild(savedLine);
        } else if (target.note) {
          const note = document.createElement("span");
          note.className = "card-note";
          note.textContent = target.note;
          meta.appendChild(note);
        }

        footer.appendChild(meta);

        if (showLocalControl && service.controlGroup && groupInfo) {
          const isMissing = groupInfo.status === "missing";
          const shouldStart = groupInfo.status === "stopped" || isMissing;
          const toggleBtn = document.createElement("button");
          toggleBtn.type = "button";
          toggleBtn.className =
            "ctrl-btn " +
            (shouldStart ? "ctrl-btn-start" : "ctrl-btn-stop") +
            (isMissing ? " is-unavailable" : "");
          toggleBtn.disabled = state.controlBusy || isMissing;
          toggleBtn.dataset.toggleGroup = service.controlGroup;
          if (isMissing) {
            toggleBtn.title = "Container not created for the active stack profile";
          }
          toggleBtn.setAttribute(
            "aria-label",
            isMissing
              ? service.name + " unavailable"
              : (shouldStart ? "Start " : "Stop ") + service.name
          );
          toggleBtn.textContent = isBusyTarget
            ? "Working…"
            : isMissing
              ? "Unavailable"
              : shouldStart
                ? "Start"
                : "Stop";
          toggleBtn.addEventListener("click", () =>
            runControlAction(
              "/api/control/groups/" +
                encodeURIComponent(service.controlGroup) +
                "/" +
                (shouldStart ? "start" : "stop"),
              service.controlGroup,
              (shouldStart ? "Started " : "Stopped ") + service.name
            )
          );
          footer.appendChild(toggleBtn);
        } else if (service.coreLabel && state.mode === "local") {
          const corePill = document.createElement("span");
          corePill.className = "core-pill";
          corePill.textContent = service.coreLabel;
          footer.appendChild(corePill);
        }

        card.appendChild(footer);
        grid.appendChild(card);
      }

      section.appendChild(grid);
      container.appendChild(section);
    }

    if (totalRendered === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = 'No services match "' + state.filter + '".';
      container.appendChild(empty);
    }

    if (focusedToggleGroup) {
      const nextBtn = container.querySelector(
        '[data-toggle-group="' + focusedToggleGroup + '"]'
      );
      if (nextBtn && !nextBtn.disabled) {
        nextBtn.focus();
      }
    }
  }

  function showToast(message) {
    const toast = document.getElementById("toast");
    toast.textContent = message;
    toast.hidden = false;
    if (toastTimer) {
      window.clearTimeout(toastTimer);
    }
    toastTimer = window.setTimeout(() => {
      toast.hidden = true;
    }, 2200);
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        showToast("Copied to clipboard");
        return;
      }
    } catch (_error) {
      // Fall back to execCommand below.
    }

    const input = document.createElement("textarea");
    input.value = text;
    input.setAttribute("readonly", "");
    input.style.position = "fixed";
    input.style.opacity = "0";
    document.body.appendChild(input);
    input.select();
    try {
      document.execCommand("copy");
      showToast("Copied to clipboard");
    } catch (_error) {
      showToast("Copy failed — select manually");
    } finally {
      document.body.removeChild(input);
    }
  }

  function renderReferenceList(containerId, items) {
    const container = document.getElementById(containerId);
    container.innerHTML = "";

    for (const item of items) {
      const row = document.createElement("div");
      row.className = "ref-item";

      const meta = document.createElement("div");
      meta.className = "ref-item-meta";

      const label = document.createElement("span");
      label.className = "ref-item-label";
      label.textContent = item.label;

      const code = document.createElement("code");
      code.className = "ref-item-code";
      code.textContent = item.value;

      meta.appendChild(label);
      meta.appendChild(code);

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "copy-btn";
      copyBtn.textContent = "Copy";
      copyBtn.addEventListener("click", () => copyText(item.value));

      row.appendChild(meta);
      row.appendChild(copyBtn);
      container.appendChild(row);
    }
  }

  async function probeUrl(url, timeoutMs) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      await fetch(url, {
        mode: "no-cors",
        cache: "no-store",
        signal: controller.signal,
      });
      return true;
    } catch (_error) {
      return false;
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function loadMetrics({ forceRefresh = false } = {}) {
    if (window.location.protocol === "file:") {
      return false;
    }
    if (metricsInFlight) {
      return "skipped";
    }
    metricsInFlight = true;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 15000);
    let succeeded = false;
    try {
      const endpoint = forceRefresh ? "/api/control/metrics?refresh=1" : "/api/control/metrics";
      const response = await fetch(endpoint, {
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) {
        return false;
      }
      const data = await response.json();
      if (data && typeof data === "object" && data.containers && data.groups) {
        state.controlAvailable = true;
        state.metrics = data;
        state.lastRefreshAt = new Date();
        state.metricsFailed = false;
        state.metricsBackoff = 0;
        state.refreshLeft = state.refreshInterval;
        succeeded = true;
        return true;
      }
      return false;
    } catch (_error) {
      return false;
    } finally {
      window.clearTimeout(timer);
      metricsInFlight = false;
      if (!succeeded) {
        state.metricsFailed = true;
        const base = state.refreshInterval > 0 ? state.refreshInterval : DEFAULT_REFRESH_SECONDS;
        state.metricsBackoff = state.metricsBackoff
          ? Math.min(60, state.metricsBackoff * 2)
          : Math.min(60, Math.max(5, base));
        state.refreshLeft = state.metricsBackoff;
      }
    }
  }

  async function loadOptionalControlStatus() {
    if (window.location.protocol === "file:") {
      state.controlAvailable = false;
      state.controlState = null;
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 2500);
    try {
      const response = await fetch("/api/control/status", {
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) {
        state.controlAvailable = false;
        state.controlState = null;
        return;
      }
      const data = await response.json();
      if (data && typeof data === "object" && data.groups) {
        state.controlAvailable = true;
        state.controlState = data;
      }
    } catch (_error) {
      state.controlAvailable = false;
      state.controlState = null;
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function refreshAll() {
    if (state.checking) {
      return;
    }
    const checkBtn = document.getElementById("check-status-btn");
    const summary = document.getElementById("reachability-summary");
    state.checking = true;
    checkBtn.disabled = true;
    checkBtn.classList.add("is-spinning");

    if (state.mode === "local" && state.controlAvailable) {
      summary.textContent = "Refreshing live metrics…";
      const result = await loadMetrics({ forceRefresh: true });
      if (result === true && state.metrics && state.metrics.totals) {
        summary.textContent =
          state.metrics.totals.running +
          " / " +
          state.metrics.totals.total +
          " containers running (live metrics).";
      } else if (result === "skipped") {
        summary.textContent = "Refresh already in progress…";
      } else {
        summary.textContent = "Metrics refresh failed (retrying automatically).";
      }
      renderReferenceList("commands-list", buildQuickCommands());
      updateHeaderState();
      renderMetricsSummary();
      renderServices();
      state.checking = false;
      checkBtn.disabled = false;
      checkBtn.classList.remove("is-spinning");
      return;
    }

    const targets = [];
    for (const section of SERVICE_SECTIONS) {
      for (const service of section.services) {
        const target = resolveServiceTarget(service);
        if (!target.disabled && target.probeUrl) {
          targets.push({ id: service.id, url: target.probeUrl });
          state.statuses.set(service.id, "checking");
        }
      }
    }
    if (targets.length === 0) {
      summary.textContent = "No exposed endpoints to check in current mode.";
      state.checking = false;
      checkBtn.disabled = false;
      checkBtn.classList.remove("is-spinning");
      return;
    }

    summary.textContent = "Checking " + targets.length + " services…";
    renderServices();
    let reachableCount = 0;
    await Promise.all(
      targets.map(async (target) => {
        const isUp = await probeUrl(target.url, 2200);
        if (isUp) {
          reachableCount += 1;
        }
        state.statuses.set(target.id, isUp ? "online" : "offline");
      })
    );
    summary.textContent =
      reachableCount +
      " / " +
      targets.length +
      " reachable (" +
      (state.mode === "online" ? "online" : "local") +
      " mode).";
    state.checking = false;
    checkBtn.disabled = false;
    checkBtn.classList.remove("is-spinning");
    renderServices();
  }

  async function runControlAction(endpoint, busyTarget, successMessage) {
    if (state.controlBusy) {
      return;
    }
    state.controlBusy = true;
    state.controlBusyTarget = busyTarget;
    updateHeaderState();
    renderServices();

    const timeoutMs = busyTarget === "all" ? 300000 : 120000;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        cache: "no-store",
        headers: { "X-MyHub-Control": "1" },
        signal: controller.signal,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        showToast(data.error || "Control action failed (HTTP " + response.status + ")");
        return;
      }
      if (data && data.groups) {
        state.controlAvailable = true;
        state.controlState = data;
      }
      await loadMetrics({ forceRefresh: true });
      showToast(successMessage);
    } catch (_error) {
      showToast("Control request failed or timed out");
    } finally {
      window.clearTimeout(timer);
      state.controlBusy = false;
      state.controlBusyTarget = null;
      renderReferenceList("commands-list", buildQuickCommands());
      updateHeaderState();
      renderMetricsSummary();
      renderServices();
    }
  }

  function scheduleNextTick() {
    if (tickTimer) {
      window.clearTimeout(tickTimer);
      tickTimer = null;
    }
    tickTimer = window.setTimeout(async () => {
      if (
        state.mode === "local" &&
        state.controlAvailable &&
        state.refreshInterval > 0 &&
        !document.hidden &&
        !state.controlBusy &&
        !state.checking
      ) {
        state.refreshLeft -= 1;
        if (state.refreshLeft <= 0) {
          await loadMetrics({ forceRefresh: false });
          updateHeaderState();
          renderMetricsSummary();
          renderServices();
        } else {
          updateClockText();
        }
      } else {
        updateClockText();
      }
      scheduleNextTick();
    }, 1000);
  }

  function setMode(nextMode) {
    if (state.mode === nextMode) {
      return;
    }
    state.mode = nextMode;
    state.statuses.clear();
    document.getElementById("reachability-summary").textContent =
      'Click "Refresh" to probe running services.';
    updateHeaderState();
    renderMetricsSummary();
    renderServices();
  }

  async function init() {
    applyTheme();
    renderReferenceList("dns-list", INTERNAL_DNS_ITEMS);

    document.getElementById("mode-local").addEventListener("click", () => setMode("local"));
    document.getElementById("mode-online").addEventListener("click", () => setMode("online"));
    document.getElementById("theme-toggle-btn").addEventListener("click", toggleTheme);
    document.getElementById("check-status-btn").addEventListener("click", refreshAll);

    document.getElementById("refresh-interval").addEventListener("change", (event) => {
      const next = Number(event.target.value);
      state.refreshInterval = VALID_INTERVALS.has(next) ? next : DEFAULT_REFRESH_SECONDS;
      state.refreshLeft = state.refreshInterval;
      try {
        window.localStorage.setItem(INTERVAL_STORAGE_KEY, String(state.refreshInterval));
      } catch (_error) {
        // Ignore storage failures.
      }
      updateClockText();
    });

    document.getElementById("service-filter").addEventListener("input", (event) => {
      state.filter = event.target.value || "";
      renderServices();
    });

    document
      .getElementById("control-start-all-btn")
      .addEventListener("click", () =>
        runControlAction("/api/control/groups/all/start", "all", "Started all optional services")
      );
    document
      .getElementById("control-stop-all-btn")
      .addEventListener("click", () =>
        runControlAction("/api/control/groups/all/stop", "all", "Stopped all optional services")
      );
    document
      .getElementById("control-sync-btn")
      .addEventListener("click", () =>
        runControlAction("/api/control/sync", "all", "Synced optional services state")
      );
    document
      .getElementById("control-apply-saved-btn")
      .addEventListener("click", () =>
        runControlAction("/api/control/sync?apply=true", "all", "Applied saved desired state")
      );

    document.addEventListener("visibilitychange", async () => {
      if (
        !document.hidden &&
        state.mode === "local" &&
        state.controlAvailable &&
        state.refreshInterval > 0 &&
        !state.controlBusy &&
        !state.checking
      ) {
        await loadMetrics({ forceRefresh: false });
        updateHeaderState();
        renderMetricsSummary();
        renderServices();
      }
      updateClockText();
    });

    await loadConfig();
    state.mode =
      hasAnyPublicConfig(state.config) || isBrowserOnPublicHost() ? "online" : "local";

    if (state.mode === "local") {
      const ok = await loadMetrics({ forceRefresh: false });
      if (ok !== true) {
        await loadOptionalControlStatus();
      }
      if (state.metrics && state.metrics.totals) {
        document.getElementById("reachability-summary").textContent =
          state.metrics.totals.running +
          " / " +
          state.metrics.totals.total +
          " containers running (live metrics).";
      }
    }

    renderReferenceList("commands-list", buildQuickCommands());
    updateHeaderState();
    renderMetricsSummary();
    renderServices();
    scheduleNextTick();
  }

  init();
})();
