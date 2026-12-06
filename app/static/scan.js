// Browser-based QR scanner (html5-qrcode). Works with laptop webcams and
// phone cameras; the decoded text is resolved by GET /api/scan.
(function () {
  const statusEl = document.getElementById('scan-status');
  const result = document.getElementById('result');
  const msg = document.getElementById('r-msg');
  let current = null;       // asset currently shown
  let busy = false;         // ignore repeated frames while a lookup runs
  let lastText = '', lastAt = 0;
  const scanner = new Html5Qrcode('reader', { verbose: false });

  function show(asset) {
    current = asset;
    result.hidden = false;
    document.getElementById('r-title').textContent = asset.name;
    document.getElementById('r-code').textContent = asset.asset_code;
    document.getElementById('r-cat').textContent = asset.category;
    document.getElementById('r-loc').textContent = asset.location;
    const st = document.getElementById('r-status');
    st.textContent = asset.status; st.className = 'badge badge-' + asset.status;
    const holder = asset.holder ? `${asset.holder.full_name} (${asset.holder.school_no}), due ${asset.due_at}` : '—';
    document.getElementById('r-holder').textContent = holder;
    const actions = document.getElementById('actions');
    actions.hidden = !asset.can_manage;
    document.getElementById('checkout').hidden = asset.status !== 'available';
    document.getElementById('checkin').hidden = asset.status !== 'loaned';
  }

  async function lookup(text) {
    const now = Date.now();
    if (busy || (text === lastText && now - lastAt < 3000)) return;
    busy = true; lastText = text; lastAt = now;
    const r = await api('GET', '/api/scan?data=' + encodeURIComponent(text));
    busy = false;
    if (r.ok) {
      statusEl.textContent = 'Scanned: ' + r.data.asset_code;
      statusEl.className = 'ok'; msg.textContent = '';
      show(r.data);
    } else {
      statusEl.textContent = 'Rejected (' + r.status + '): ' + r.data.error;
      statusEl.className = 'error';
      result.hidden = true;
    }
  }

  document.getElementById('start').addEventListener('click', async () => {
    try {
      await scanner.start({ facingMode: 'environment' }, { fps: 10, qrbox: 240 }, lookup, () => {});
      statusEl.textContent = 'Point the camera at an asset label…';
    } catch (err) {
      statusEl.textContent = 'Camera unavailable: ' + err;
      statusEl.className = 'error';
    }
  });

  document.getElementById('file').addEventListener('change', async (e) => {
    if (!e.target.files.length) return;
    try { await lookup(await scanner.scanFile(e.target.files[0], false)); }
    catch (_) { statusEl.textContent = 'No QR code found in the photo.'; statusEl.className = 'error'; }
  });

  async function refresh() {
    const r = await api('GET', '/api/scan?data=' + encodeURIComponent(lastText));
    if (r.ok) show(r.data);
  }

  document.getElementById('checkout').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const r = await api('POST', `/api/assets/${current.asset_code}/checkout`,
                        { school_no: f.school_no, days: Number(f.days) });
    msg.textContent = r.ok ? `Checked out to ${r.data.borrower}, due ${r.data.due_at}` : r.data.error;
    msg.className = r.ok ? 'ok' : 'error';
    await refresh();
  });

  document.getElementById('checkin').addEventListener('click', async () => {
    const r = await api('POST', `/api/assets/${current.asset_code}/checkin`);
    msg.textContent = r.ok ? 'Returned. Asset is available again.' : r.data.error;
    msg.className = r.ok ? 'ok' : 'error';
    await refresh();
  });
})();
