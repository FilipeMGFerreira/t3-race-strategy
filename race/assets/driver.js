function gapToCarAhead(cars, car, ahead) {
  if (!ahead || car === ahead) return null;
  const laps = (Number(ahead.laps) || 0) - (Number(car.laps) || 0);
  if (laps > 0) return laps + (laps === 1 ? ' lap' : ' laps');
  if (Number.isFinite(car.leader) && Number.isFinite(ahead.leader)) return Math.max(0, car.leader - ahead.leader);
  const from = cars.indexOf(ahead);
  const to = cars.indexOf(car);
  if (from < 0 || to <= from) return null;
  const between = cars.slice(from + 1, to + 1);
  if (!between.every(item => Number.isFinite(item.ahead))) return null;
  return between.reduce((sum, item) => sum + item.ahead, 0);
}

function standingsWindow(cars, teamCar, category) {
  const source = Array.isArray(cars) ? cars : [];
  const list = (category ? source.filter(car => car.category === category) : source).slice();
  const index = list.findIndex(car => car.no === teamCar);
  if (index < 0) return {place: null, total: list.length, lines: []};
  const picks = index === 0 ? [0, 1, 2]
    : index === list.length - 1 ? [list.length - 3, list.length - 2, list.length - 1]
    : [index - 1, index, index + 1];
  const lines = picks.filter(item => item >= 0 && item < list.length).map(item => {
    const car = list[item];
    const ahead = item > 0 ? list[item - 1] : null;
    return {
      place: item + 1, no: car.no, team: car.team || '', you: car.no === teamCar,
      gap: ahead ? gapToCarAhead(source, car, ahead) : null,
    };
  });
  return {place: index + 1, total: list.length, lines};
}

const t3DriverArea = {gapToCarAhead, standingsWindow};
if (typeof module !== 'undefined' && module.exports) module.exports = t3DriverArea;
if (typeof window !== 'undefined') window.t3DriverArea = t3DriverArea;

if (typeof window !== 'undefined' && window.t3Driver && window.t3Proposal) {
  const boot = window.t3Driver;
  const proposal = window.t3Proposal;
  const sections = new Map(Object.entries(boot.sections || {}));
  let timing = null;
  let timingAt = 0;
  let liveTiming = boot.source !== 'sample';

  const $ = id => document.getElementById(id);
  const text = (id, value) => { const node = $(id); if (node) node.textContent = value; };

  function sameName(left, right) {
    return String(left || '').trim() === String(right || '').trim();
  }
  function clock(seconds) {
    if (!Number.isFinite(seconds)) return '—';
    const sign = seconds < 0 ? '−' : '';
    const total = Math.max(0, Math.floor(Math.abs(seconds)));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor(total % 3600 / 60);
    const secs = total % 60;
    return sign + [hours, minutes, secs].map(part => String(part).padStart(2, '0')).join(':');
  }
  function hoursUntil(seconds) {
    if (!Number.isFinite(seconds)) return '—';
    const total = Math.max(0, Math.round(seconds));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor(total % 3600 / 60);
    if (hours && minutes) return hours + ' h ' + minutes + ' min';
    if (hours) return hours + ' h';
    return minutes + ' min';
  }
  function lapLabel(seconds) {
    const minutes = Math.floor(seconds / 60);
    const remain = (seconds - minutes * 60).toFixed(3).padStart(6, '0');
    return minutes + ':' + remain;
  }
  function gapLabel(gap) {
    if (gap == null || gap === '') return '—';
    return typeof gap === 'number' ? gap.toFixed(1) + 's' : String(gap);
  }
  function stopLabel(stop) {
    if (!stop) return 'Finish';
    const kind = stop.kind === 'long' ? 'Long stop' : stop.kind === 'short' ? 'Short stop' : 'Stop';
    const service = [stop.tyres ? 'tyres' : '', stop.brakes ? 'brakes' : ''].filter(Boolean).join(', ');
    return service ? kind + ' · ' + service : kind;
  }
  function driverWeightLabel() {
    let saved = {};
    try { saved = JSON.parse(sections.get('portimao-248-ballast-v1')?.value || '{}'); } catch { saved = {}; }
    const weights = saved && saved.weights ? saved.weights : {};
    const name = String(boot.driverName || '').trim();
    let raw = weights[name];
    if (raw == null) {
      const key = Object.keys(weights).find(item => sameName(item, name));
      if (key) raw = weights[key];
    }
    const number = Number(raw);
    if (!Number.isFinite(number) || number <= 0) return 'Not set';
    const rounded = Math.round(number * 10) / 10;
    return (Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1)) + ' kg';
  }
  function carNumber() {
    const parsed = Number(sections.get('portimao-team-number-v1')?.value);
    return Number.isInteger(parsed) && parsed > 0 ? parsed : Number(boot.car) || 248;
  }
  function elapsedNow() {
    if (!timing) return null;
    const rate = Number(timing.playbackRate);
    const playback = Number.isFinite(rate) && rate > 0 ? rate : 1;
    return (Number(timing.elapsed) || 0) + (performance.now() - timingAt) / 1000 * playback;
  }
  function activePlan() {
    let saved = {};
    try { saved = JSON.parse(sections.get('portimao-24h-plan-v1')?.value || '{}'); } catch { saved = {}; }
    let alternate = null;
    try { alternate = JSON.parse(sections.get('portimao-alternative-plan-v1')?.value || 'null'); } catch { alternate = null; }
    const settings = {...proposal.defaults, ...(saved.config || {})};
    const stops = Array.isArray(saved.stops) && saved.stops.length ? saved.stops : proposal.newStops(settings);
    const stints = proposal.referencePlan(settings, stops, alternate) || [];
    return stints.map((stint, index) => ({...stint, number: index + 1}));
  }
  function ourCar(cars) {
    const number = carNumber();
    return (cars || []).find(car => Number(car.no) === number) || null;
  }
  function bestLap(car) {
    let best = null;
    for (const lap of car?.lapTimes || []) {
      if (lap.condition === 'Pit lap' || !Number.isFinite(lap.seconds) || !sameName(lap.driver, boot.driverName)) continue;
      if (best == null || lap.seconds < best) best = lap.seconds;
    }
    return best;
  }
  function paintLines(listId, window) {
    const list = $(listId);
    list.replaceChildren();
    for (const line of window.lines) {
      const row = document.createElement('li');
      row.className = line.you ? 'you' : '';
      const place = document.createElement('span');
      place.textContent = line.you ? 'You' : 'P' + line.place;
      const who = document.createElement('span');
      who.textContent = '#' + line.no + (line.team ? '  ' + line.team : '');
      const gap = document.createElement('span');
      gap.textContent = gapLabel(line.gap);
      row.append(place, who, gap);
      list.append(row);
    }
  }
  function paintCard(prefix, window) {
    if (window.place == null) {
      text(prefix + '-place', '—');
      text(prefix + '-of', '');
      $(prefix + '-lines').replaceChildren();
      return;
    }
    text(prefix + '-place', 'P' + window.place);
    text(prefix + '-of', 'of ' + window.total);
    paintLines(prefix + '-lines', window);
  }
  function paint() {
    const plan = activePlan();
    const mine = plan.filter(stint => sameName(stint.driver, boot.driverName));
    const elapsed = elapsedNow();
    const car = timing ? ourCar(timing.cars) : null;
    const inCar = Boolean(car && sameName(car.driver, boot.driverName));
    const covering = elapsed == null ? null : mine.find(stint => elapsed >= stint.start && elapsed < stint.finish);
    const upcoming = elapsed == null ? null : mine.find(stint => stint.start > elapsed);
    const target = inCar && covering ? covering.finish : !inCar && upcoming ? upcoming.start : null;
    const remaining = target == null || elapsed == null ? null : target - elapsed;
    text('countdown', remaining == null ? '—' : remaining < 0 ? 'Due' : clock(remaining));
    text('countdown-label', inCar ? 'Left in the car' : 'Until you get in');
    if (inCar) text('hours', 'In the car');
    else if (upcoming && elapsed != null) text('hours', hoursUntil(upcoming.start - elapsed));
    else text('hours', liveTiming ? '—' : 'No live session');
    const next = inCar ? upcoming : upcoming;
    text('next-stint', next ? 'Stint ' + next.number + ' · ' + clock(next.start) : 'No further stint');
    text('best-lap', car && bestLap(car) != null ? lapLabel(bestLap(car)) : '—');
    text('session-name', timing?.name || (liveTiming ? 'Waiting for timing' : 'No live session'));
    text('driver-weight', driverWeightLabel());
    const note = $('name-note');
    note.hidden = !plan.length || plan.some(stint => sameName(stint.driver, boot.driverName));

    const body = $('stints');
    body.replaceChildren();
    for (const stint of mine) {
      const state = elapsed == null ? 'Scheduled'
        : elapsed >= stint.finish ? 'Done'
        : elapsed >= stint.start ? 'Now' : 'Upcoming';
      const row = document.createElement('tr');
      for (const value of [
        stint.number, clock(stint.start), clock(stint.finish), clock(stint.seconds), stopLabel(stint.stop), state,
      ]) {
        const cell = document.createElement('td');
        cell.textContent = value;
        row.append(cell);
      }
      if (state === 'Now') row.className = 'now';
      body.append(row);
    }
    $('stint-empty').hidden = mine.length > 0;

    const cars = timing?.cars || [];
    const number = carNumber();
    paintCard('overall', standingsWindow(cars, number));
    const category = car?.category;
    if (category) paintCard('class', standingsWindow(cars, number, category));
    else paintCard('class', {place: null, total: 0, lines: []});
    text('class-kicker', category || 'Class');
  }

  async function loadState() {
    try {
      const response = await fetch(boot.stateUrl, {cache: 'no-store', signal: AbortSignal.timeout(8000)});
      if (!response.ok) return;
      const payload = await response.json();
      sections.clear();
      for (const [key, section] of Object.entries(payload.sections || {})) sections.set(key, section);
      paint();
    } catch {
      // Keep the last plan on screen while the connection recovers.
    }
  }
  async function loadTiming() {
    if (!liveTiming) return;
    try {
      const response = await fetch(boot.timingUrl, {cache: 'no-store', signal: AbortSignal.timeout(8000)});
      if (response.status === 404) {
        liveTiming = false;
        timing = null;
        paint();
        return;
      }
      if (!response.ok) return;
      timing = await response.json();
      timingAt = performance.now();
      paint();
    } catch {
      // Keep the last snapshot and let the countdown coast.
    }
  }

  paint();
  void loadState();
  void loadTiming();
  setInterval(loadState, 5000);
  setInterval(() => { if (liveTiming) void loadTiming(); }, 1000);
  setInterval(paint, 100);
}
