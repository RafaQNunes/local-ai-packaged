(function () {
  "use strict";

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
    hardDrive:
      '<line x1="22" y1="12" x2="2" y2="12"></line><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"></path><line x1="6" y1="16" x2="6.01" y2="16"></line><line x1="10" y1="16" x2="10.01" y2="16"></line>',
    gateway:
      '<rect x="3" y="3" width="6" height="6" rx="1"></rect><rect x="15" y="3" width="6" height="6" rx="1"></rect><rect x="9" y="15" width="6" height="6" rx="1"></rect><path d="M6 9v2a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V9M12 13v2"></path>',
  };

  const SERVICE_GROUPS = [
    {
      id: "ai-agents",
      title: "AI & Agents",
      services: [
        {
          id: "open-webui",
          name: "Open WebUI",
          configKey: "webui",
          localUrl: "http://localhost:8080",
          internalDns: "http://open-webui:8080",
          description: "Chat interface for local Ollama models.",
          icon: "chat",
        },
        {
          id: "n8n",
          name: "n8n",
          configKey: "n8n",
          localUrl: "http://localhost:5678",
          probePath: "/healthz",
          internalDns: "http://n8n:5678",
          description: "Workflow automation and AI agent orchestration.",
          icon: "workflow",
        },
        {
          id: "langflow",
          name: "Langflow",
          configKey: "langflow",
          localUrl: "http://localhost:7860",
          internalDns: "http://langflow:7860",
          description: "Visual low-code RAG and multi-agent flow builder.",
          icon: "flow",
        },
        {
          id: "ollama",
          name: "Ollama API",
          configKey: "ollama",
          localUrl: "http://localhost:11434",
          internalDns: "http://ollama:11434",
          description: "Local LLM & embedding inference endpoint.",
          icon: "cpu",
          onlineNote: "Commented in Caddyfile by default (no built-in auth).",
          defaultCommentedInCaddy: true,
        },
        {
          id: "litellm",
          name: "LiteLLM Gateway",
          configKey: "litellm",
          localUrl: "http://localhost:4000/ui",
          probeUrl: "http://localhost:4000/health/liveliness",
          internalDns: "http://litellm:4000/v1",
          description: "Unified AI gateway, virtual keys, budgets, and provider credential vault.",
          icon: "gateway",
          onlineNote: "Commented in Caddyfile by default (enable only with strong LITELLM_UI_PASSWORD).",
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
          name: "Supabase Studio",
          configKey: "supabase",
          localUrl: "http://localhost:8000",
          internalDns: "http://kong:8000",
          description: "Postgres + pgvector, Auth, Storage, and API gateway.",
          icon: "database",
        },
        {
          id: "qdrant",
          name: "Qdrant Dashboard",
          configKey: null,
          localUrl: "http://localhost:6333/dashboard",
          probeUrl: "http://localhost:6333/healthz",
          internalDns: "http://qdrant:6333",
          description: "High-performance vector database dashboard and API.",
          icon: "layers",
          localOnly: true,
          onlineNote: "Local-only service (not routed through Caddy).",
        },
        {
          id: "neo4j",
          name: "Neo4j Browser",
          configKey: "neo4j",
          localUrl: "http://localhost:7474",
          internalDns: "http://neo4j:7474",
          description: "Knowledge graph browser for GraphRAG and LightRAG.",
          icon: "graph",
        },
        {
          id: "searxng",
          name: "SearXNG",
          configKey: "searxng",
          localUrl: "http://localhost:8081",
          internalDns: "http://searxng:8080",
          description: "Privacy-respecting metasearch engine (Redis-backed).",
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
          name: "Langfuse",
          configKey: "langfuse",
          localUrl: "http://localhost:3000",
          internalDns: "http://langfuse-web:3000",
          description: "LLM tracing, prompt management, and agent observability.",
          icon: "activity",
        },
        {
          id: "minio",
          name: "MinIO Console",
          configKey: null,
          localUrl: "http://localhost:9011",
          probeUrl: "http://localhost:9010/minio/health/live",
          internalDns: "http://minio:9000",
          description: "S3-compatible object storage console for Langfuse.",
          icon: "hardDrive",
          localOnly: true,
          onlineNote: "Local-only service (not routed through Caddy).",
        },
      ],
    },
  ];

  const QUICK_COMMANDS = [
    {
      label: "Preflight check (read-only)",
      value: "python start_services.py --profile gpu-nvidia --check",
    },
    {
      label: "Start stack (NVIDIA, private)",
      value: "python start_services.py --profile gpu-nvidia",
    },
    {
      label: "Optional services status",
      value: "python manage_services.py status",
    },
    {
      label: "Stop optional service (e.g. langfuse)",
      value: "python manage_services.py stop langfuse",
    },
    {
      label: "Start optional service (e.g. langfuse)",
      value: "python manage_services.py start langfuse",
    },
    {
      label: "Stop or start all optional services",
      value: "python manage_services.py stop all",
    },
    {
      label: "Reapply saved desired state",
      value: "python manage_services.py sync --apply-desired",
    },
    {
      label: "Backup LiteLLM schema (Supabase DB)",
      value: "python manage_litellm.py backup",
    },
    {
      label: "Export LiteLLM keys (masked)",
      value: "python manage_litellm.py export-keys",
    },
    {
      label: "Export LiteLLM provider keys (decrypted YAML)",
      value: "python manage_litellm.py export-keys --include-secrets --format yaml",
    },
    {
      label: "Upgrade images & restart",
      value: "python start_services.py --profile gpu-nvidia --environment private --upgrade",
    },
    {
      label: "Stop stack (private)",
      value:
        "docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile gpu-nvidia down",
    },
  ];

  const INTERNAL_DNS_ITEMS = [
    { label: "Ollama", value: "http://ollama:11434" },
    { label: "LiteLLM Gateway (OpenAI API)", value: "http://litellm:4000/v1" },
    { label: "n8n", value: "http://n8n:5678" },
    { label: "Qdrant", value: "http://qdrant:6333" },
    { label: "Kong (Supabase)", value: "http://kong:8000" },
    { label: "Langfuse Web", value: "http://langfuse-web:3000" },
    { label: "Supabase Postgres", value: "db:5432" },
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
    "litellm",
  ];

  const state = {
    mode: "local",
    config: {},
    configSource: "default",
    filter: "",
    statuses: new Map(),
    checking: false,
    controlAvailable: false,
    controlState: null,
    controlBusy: false,
    controlBusyTarget: null,
  };

  let toastTimer = null;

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
          (service.probePath
            ? service.localUrl.replace(/\/+$/, "") + service.probePath
            : service.localUrl),
        displayUrl: service.localUrl,
        disabled: false,
        note: null,
        badgeOverride: null,
      };
    }

    if (service.localOnly) {
      return {
        url: null,
        probeUrl: null,
        displayUrl: "Local only (" + service.localUrl + ")",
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
        return "Stopped (optional)";
      case "partial":
        return "Partial";
      case "missing":
        return "Missing";
      case "offline":
        return "Unreachable";
      case "checking":
        return "Checking…";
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

  function updateHeaderState() {
    const localBtn = document.getElementById("mode-local");
    const onlineBtn = document.getElementById("mode-online");
    const envBadge = document.getElementById("env-badge");
    const sourceBadge = document.getElementById("config-source-badge");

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

    sourceBadge.textContent = "Config: " + state.configSource;
  }

  function renderServices() {
    const container = document.getElementById("services-container");
    container.innerHTML = "";
    const query = state.filter.trim().toLowerCase();
    let totalRendered = 0;

    for (const group of SERVICE_GROUPS) {
      const visibleServices = group.services.filter((service) => {
        if (!query) {
          return true;
        }
        return (
          service.name.toLowerCase().includes(query) ||
          service.description.toLowerCase().includes(query) ||
          service.internalDns.toLowerCase().includes(query) ||
          group.title.toLowerCase().includes(query)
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
      heading.textContent = group.title;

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
        const statusKey = target.badgeOverride || state.statuses.get(service.id) || "idle";

        const card = document.createElement(target.disabled ? "article" : "a");
        card.className = "service-card" + (target.disabled ? " is-disabled" : "");
        card.dataset.serviceId = service.id;

        if (!target.disabled && target.url) {
          card.href = target.url;
          card.target = "_blank";
          card.rel = "noopener noreferrer";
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
        title.textContent = service.name;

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

        const footer = document.createElement("div");
        footer.className = "card-footer";

        const urlRow = document.createElement("div");
        urlRow.className = "card-url-row";

        const urlText = document.createElement("span");
        urlText.className = "card-url";
        urlText.textContent = target.displayUrl;
        urlRow.appendChild(urlText);

        footer.appendChild(urlRow);

        if (target.note) {
          const note = document.createElement("span");
          note.className = "card-note";
          note.textContent = target.note;
          footer.appendChild(note);
        }

        card.appendChild(top);
        card.appendChild(desc);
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
    }, 2000);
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

  async function checkAllStatuses() {
    if (state.checking) {
      return;
    }

    const checkBtn = document.getElementById("check-status-btn");
    const summary = document.getElementById("reachability-summary");
    const targets = [];

    for (const group of SERVICE_GROUPS) {
      for (const service of group.services) {
        const target = resolveServiceTarget(service);
        if (!target.disabled && target.probeUrl) {
          targets.push({ id: service.id, url: target.probeUrl });
          state.statuses.set(service.id, "checking");
        }
      }
    }

    if (targets.length === 0) {
      summary.textContent = "No exposed endpoints to check in current mode.";
      return;
    }

    state.checking = true;
    checkBtn.disabled = true;
    checkBtn.classList.add("is-spinning");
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

    state.checking = false;
    checkBtn.disabled = false;
    checkBtn.classList.remove("is-spinning");
    summary.textContent =
      reachableCount +
      " / " +
      targets.length +
      " reachable (" +
      (state.mode === "online" ? "online" : "local") +
      " mode).";
    renderServices();
  }

  function applyControlStateToServiceStatuses(controlSnapshot) {
    if (!controlSnapshot || typeof controlSnapshot !== "object" || !controlSnapshot.groups) {
      return;
    }
    for (const group of Object.values(controlSnapshot.groups)) {
      if (!group || !Array.isArray(group.dashboard_services)) {
        continue;
      }
      const mappedStatus =
        group.status === "running"
          ? "online"
          : group.status === "stopped"
            ? "stopped"
            : group.status === "partial"
              ? "partial"
              : group.status === "missing"
                ? "missing"
                : "idle";
      for (const serviceId of group.dashboard_services) {
        state.statuses.set(serviceId, mappedStatus);
      }
    }
  }

  function formatShortTimestamp(isoValue) {
    if (typeof isoValue !== "string" || !isoValue) {
      return "";
    }
    const parsed = new Date(isoValue);
    if (Number.isNaN(parsed.getTime())) {
      return isoValue;
    }
    return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }

  function renderOptionalControls() {
    const panel = document.getElementById("optional-controls");
    if (!panel) {
      return;
    }
    if (!state.controlAvailable || !state.controlState || state.mode !== "local") {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;

    const syncBadge = document.getElementById("control-sync-badge");
    const meta = document.getElementById("control-meta");
    const applySavedBtn = document.getElementById("control-apply-saved-btn");
    const startAllBtn = document.getElementById("control-start-all-btn");
    const stopAllBtn = document.getElementById("control-stop-all-btn");
    const syncBtn = document.getElementById("control-sync-btn");
    const grid = document.getElementById("optional-groups-grid");

    const inSync = Boolean(state.controlState.in_sync);
    syncBadge.textContent = inSync ? "Synced" : "Drift detected";
    syncBadge.className = "badge " + (inSync ? "badge-online" : "badge-warn");

    const updatedTime = formatShortTimestamp(state.controlState.updated_at);
    const updatedBy = state.controlState.updated_by || "unknown";
    meta.textContent = updatedTime ? "Updated " + updatedTime + " (" + updatedBy + ")" : "";

    applySavedBtn.hidden = inSync;
    applySavedBtn.disabled = state.controlBusy;
    startAllBtn.disabled = state.controlBusy;
    stopAllBtn.disabled = state.controlBusy;
    syncBtn.disabled = state.controlBusy;

    grid.innerHTML = "";
    const groups = Object.values(state.controlState.groups || {});
    for (const group of groups) {
      const card = document.createElement("div");
      card.className = "optional-card";

      const top = document.createElement("div");
      top.className = "optional-card-top";

      const name = document.createElement("h3");
      name.className = "optional-card-name";
      name.textContent = group.label || group.name;

      const isBusyTarget =
        state.controlBusy &&
        (state.controlBusyTarget === group.name || state.controlBusyTarget === "all");

      const chipState = isBusyTarget
        ? "checking"
        : group.status === "running"
          ? "online"
          : group.status === "stopped"
            ? "stopped"
            : group.status === "partial"
              ? "partial"
              : "missing";

      const chip = document.createElement("span");
      chip.className = "status-chip";
      chip.dataset.state = chipState;

      const dot = document.createElement("span");
      dot.className = "status-dot";
      dot.setAttribute("aria-hidden", "true");

      const chipText = document.createElement("span");
      chipText.textContent = isBusyTarget
        ? "Working…"
        : group.status === "running"
          ? "Running"
          : group.status === "stopped"
            ? "Stopped"
            : group.status === "partial"
              ? "Partial"
              : "Missing";

      chip.appendChild(dot);
      chip.appendChild(chipText);
      top.appendChild(name);
      top.appendChild(chip);

      const desc = document.createElement("p");
      desc.className = "optional-card-desc";
      desc.textContent = group.description || "";

      const footer = document.createElement("div");
      footer.className = "optional-card-footer";

      const drift = document.createElement("span");
      drift.className = "optional-drift";
      drift.textContent = group.in_sync
        ? "saved: " + (group.desired ? "on" : "off")
        : "saved: " + (group.desired ? "on" : "off") + " != " + group.status;

      const shouldStart = group.status === "stopped" || group.status === "missing";
      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "ctrl-btn " + (shouldStart ? "ctrl-btn-start" : "ctrl-btn-stop");
      toggleBtn.disabled = state.controlBusy;
      toggleBtn.textContent = shouldStart ? "Start" : "Stop";
      toggleBtn.addEventListener("click", () =>
        runControlAction(
          "/api/control/groups/" + encodeURIComponent(group.name) + "/" + (shouldStart ? "start" : "stop"),
          group.name,
          (shouldStart ? "Started " : "Stopped ") + (group.label || group.name)
        )
      );

      footer.appendChild(drift);
      footer.appendChild(toggleBtn);

      card.appendChild(top);
      card.appendChild(desc);
      card.appendChild(footer);
      grid.appendChild(card);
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
        applyControlStateToServiceStatuses(data);
      } else {
        state.controlAvailable = false;
        state.controlState = null;
      }
    } catch (_error) {
      state.controlAvailable = false;
      state.controlState = null;
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function runControlAction(endpoint, busyTarget, successMessage) {
    if (state.controlBusy) {
      return;
    }
    state.controlBusy = true;
    state.controlBusyTarget = busyTarget;
    renderOptionalControls();

    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 120000);
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        cache: "no-store",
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
        applyControlStateToServiceStatuses(data);
      }
      showToast(successMessage);
    } catch (_error) {
      showToast("Control request failed or timed out");
    } finally {
      window.clearTimeout(timer);
      state.controlBusy = false;
      state.controlBusyTarget = null;
      renderOptionalControls();
      renderServices();
    }
  }

  function setMode(nextMode) {
    if (state.mode === nextMode) {
      return;
    }
    state.mode = nextMode;
    state.statuses.clear();
    if (nextMode === "local" && state.controlState) {
      applyControlStateToServiceStatuses(state.controlState);
    }
    document.getElementById("reachability-summary").textContent =
      'Click "Check Status" to probe running services.';
    updateHeaderState();
    renderOptionalControls();
    renderServices();
  }

  async function init() {
    renderReferenceList("commands-list", QUICK_COMMANDS);
    renderReferenceList("dns-list", INTERNAL_DNS_ITEMS);

    document
      .getElementById("mode-local")
      .addEventListener("click", () => setMode("local"));
    document
      .getElementById("mode-online")
      .addEventListener("click", () => setMode("online"));
    document
      .getElementById("check-status-btn")
      .addEventListener("click", checkAllStatuses);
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

    await loadConfig();
    state.mode =
      hasAnyPublicConfig(state.config) || isBrowserOnPublicHost() ? "online" : "local";

    if (state.mode === "local") {
      await loadOptionalControlStatus();
    }

    updateHeaderState();
    renderOptionalControls();
    renderServices();
  }

  init();
})();
