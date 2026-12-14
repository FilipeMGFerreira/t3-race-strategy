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
      : saving || pending.size ? 'Saving workspace…'
      : remoteChanges ? 'Workspace updates available'
      : workspace.role === 'viewer' ? 'Viewer access' : 'Workspace up to date';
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
      if (workspace.role === 'viewer') throw new Error('Viewer access is read-only');
      if ((pending.get(key) ?? sections.get(key)?.value) === value) return;
      pending.set(key,value);
      void save();
    }
  };

  document.addEventListener('DOMContentLoaded', () => {
    const banner = document.createElement('aside');
    banner.setAttribute('aria-label','Race workspace');
    banner.style.cssText = 'display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:10px 24px;background:#0d2834';
    const home = document.createElement('a');
    home.href = '/';
    home.textContent = 'Workspaces';
    const name = document.createElement('strong');
    name.textContent = workspace.name;
    status = document.createElement('span');
    status.setAttribute('role','status');
    refresh = document.createElement('button');
    refresh.textContent = 'Reload workspace';
    refresh.onclick = () => {
      if (pending.size && !confirm('Reload and discard unsaved changes in this tab?')) return;
      pending.clear();
      location.reload();
    };
    draft = document.createElement('button');
    draft.textContent = 'Download unsaved draft';
    draft.onclick = () => {
      const file = new Blob([JSON.stringify(Object.fromEntries(pending),null,2)],{type:'application/json'});
      const url = URL.createObjectURL(file);
      const link = document.createElement('a');
      link.href = url;
      link.download = 't3-unsaved-workspace-draft.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url),1000);
    };
    const logout = document.createElement('form');
    logout.method = 'post';
    logout.action = '/logout/';
    const csrf = document.createElement('input');
    csrf.type = 'hidden';
    csrf.name = 'csrfmiddlewaretoken';
    csrf.value = workspace.csrf;
    const signOut = document.createElement('button');
    signOut.textContent = 'Sign out';
    logout.append(csrf,signOut);
    banner.append(home,name,status,refresh,draft,logout);
    document.querySelector('.app-nav').before(banner);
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
