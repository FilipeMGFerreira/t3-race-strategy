(() => {
  const workspace = window.t3Workspace;
  const sections = new Map(Object.entries(workspace.sections));
  const sharedKeys = new Set([
    'portimao-team-number-v1', 'portimao-24h-plan-v1', 'portimao-248-actual-overrides-v1',
    'portimao-248-ballast-v1', 'portimao-alternative-plan-v1',
    'portimao-tracker-event-v1', 'portimao-248-pit-box-to-exit'
  ]);
  const prefix = 't3:' + workspace.id + ':' + workspace.user + ':';
  const pending = new Map();
  const problems = new Map();
  let saving = false;
  let remoteChanges = false;
  let status, refresh, draft;

  function displayStatus() {
    if (!status) return;
    status.textContent = problems.size ? [...problems.values()][0]
      : saving || pending.size ? 'Saving…'
      : remoteChanges ? 'Updates available'
      : workspace.canEdit === false ? 'Read-only' : 'Up to date';
    status.dataset.state = problems.size ? 'problem' : saving || pending.size ? 'busy'
      : remoteChanges ? 'update' : workspace.canEdit === false ? 'view' : 'ok';
    refresh.hidden = !remoteChanges && !problems.size;
    draft.hidden = !problems.size;
  }
  async function save() {
    if (saving) return;
    saving = true;
    displayStatus();
    try {
      for (const [key, value] of pending) {
        if (problems.has(key)) continue;
        const section = sections.get(key);
        const response = await fetch(workspace.stateUrl, {
          method: 'POST',
          headers: {'Content-Type':'application/json','X-CSRFToken':workspace.csrf},
          body: JSON.stringify({key,value,revision:section?.revision ?? 0}),
          signal: AbortSignal.timeout(8000)
        });
        if (!response.ok || response.redirected) {
          problems.set(key, response.status === 409
            ? 'Another engineer saved this section first. Download your draft before reloading.'
            : 'Workspace save failed. Download your draft before reloading.');
          continue;
        }
        const {revision} = await response.json();
        if (pending.get(key) === value) pending.delete(key);
        sections.set(key,{value,revision});
      }
    } catch {
      for (const key of pending.keys()) {
        problems.set(key, 'Connection lost. Download your draft before reloading.');
      }
    } finally {
      saving = false;
      displayStatus();
      if ([...pending.keys()].some(key => !problems.has(key))) void save();
    }
  }
  window.t3Source = workspace.source;
  window.t3Storage = {
    getItem(key) {
      return sharedKeys.has(key) ? pending.get(key) ?? sections.get(key)?.value ?? null
        : localStorage.getItem(prefix + key);
    },
    setItem(key, value) {
      if (!sharedKeys.has(key)) {
        localStorage.setItem(prefix + key,value);
        return;
      }
      if (workspace.canEdit === false) throw new Error('Read-only access');
      if ((pending.get(key) ?? sections.get(key)?.value) === value) return;
      pending.set(key,value);
      void save();
    }
  };

  document.addEventListener('DOMContentLoaded', () => {
    const icons = {
      restart: '<path d="M19.5 12a7.5 7.5 0 1 1-2.15-5.25"/><path d="M19.5 4.25V9h-4.75"/>',
      download: '<path d="M12 4.5v10M8 11l4 3.5L16 11M5.5 18.5h13"/>',
      message: '<path d="M5.5 4.5h13a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H11l-4.5 3.5v-3.5h-1a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z"/><path d="M8 9h8M8 12.25h5"/>',
      pit: '<rect x="3.5" y="4.5" width="17" height="11.5" rx="1.75"/><path d="M8 19.75h8M12 16v3.75"/>',
    };
    const iconMarkup = (icon, label) =>
      `<svg class="menu-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">${icons[icon] || ''}</svg><span>${label}</span>`;
    const withIcon = (el, icon, label) => {
      el.type = 'button';
      el.innerHTML = iconMarkup(icon, label);
      return el;
    };
    const tools = document.createElement('aside');
    tools.className = 'workspace-sync';
    tools.setAttribute('aria-label', 'Workspace tools');
    const name = document.createElement('strong');
    name.textContent = workspace.name;
    name.title = workspace.name;
    status = document.createElement('span');
    status.setAttribute('role','status');
    refresh = withIcon(document.createElement('button'), 'restart', 'Reload');
    refresh.onclick = () => {
      if (pending.size && !confirm('Reload and discard unsaved changes in this tab?')) return;
      pending.clear();
      location.reload();
    };
    draft = withIcon(document.createElement('button'), 'download', 'Download draft');
    draft.onclick = () => {
      const file = new Blob([JSON.stringify(Object.fromEntries(pending),null,2)],{type:'application/json'});
      const url = URL.createObjectURL(file);
      const link = document.createElement('a');
      link.href = url;
      link.download = 't3-unsaved-workspace-draft.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url),1000);
    };
    const info = document.createElement('div');
    info.className = 'workspace-info';
    info.append(name, status);
    const links = document.createElement('div');
    links.className = 'workspace-links';
    for (const [url, icon, label] of [[workspace.messageUrl, 'message', 'Send message'], [workspace.boardUrl, 'pit', 'TV Board']]) {
      if (!url) continue;
      const link = document.createElement('a');
      link.href = url;
      link.className = 'workspace-tool';
      link.innerHTML = iconMarkup(icon, label);
      links.append(link);
    }
    tools.append(info, links, refresh, draft);
    document.querySelector('.app-nav').before(tools);
    displayStatus();

    async function checkUpdates() {
      if (document.hidden || saving) return;
      try {
        const response = await fetch(workspace.stateUrl,{signal:AbortSignal.timeout(5000)});
        if (response.redirected) { location.assign('/login/'); return; }
        if (!response.ok) return;
        const latest = await response.json();
        if (latest.epoch !== workspace.epoch || Object.entries(latest.sections).some(
          ([key,section]) => section.revision > (sections.get(key)?.revision ?? 0)
        )) {
          remoteChanges = true;
          displayStatus();
        }
      } catch {
        // Keep the loaded plan visible while the connection recovers.
      }
    }
    setInterval(checkUpdates,5000);
    window.addEventListener('beforeunload',event => {
      if (pending.size) { event.preventDefault(); event.returnValue = ''; }
    });
  });
})();
