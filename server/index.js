require('dotenv').config();
const express = require('express');
const cors = require('cors');
const path = require('path');
const fs = require('fs');
const archiver = require('archiver');
const jwt = require('jsonwebtoken');

const app = express();
const PORT = process.env.PORT || 3001;

// Database
const db = require('./database');

// Trust proxy (Cloudflare/Render) so req.ip shows real client IP
app.set('trust proxy', true);

// Middleware
app.use(cors());
app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ limit: '50mb', extended: true }));

// Serve static guide files
app.use('/guides', express.static(path.join(__dirname, '../client/guides')));

// Version
const pkg = require('../package.json');
app.get('/api/version', (req, res) => res.json({ version: pkg.version }));

// API Routes
app.use('/api', require('./routes')(db));

// PWA Manifest
app.get('/manifest.json', (req, res) => {
  res.json({
    name: 'Kassets',
    short_name: 'Kassets',
    description: 'Multi-Company Asset Management',
    start_url: '/',
    display: 'standalone',
    background_color: '#0f172a',
    theme_color: '#0f172a',
    icons: [
      { src: 'data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 100 100%27%3E%3Ccircle cx=%2750%27 cy=%2750%27 r=%2748%27 fill=%27%23ffd700%27 stroke=%27%23d4a000%27 stroke-width=%274%27/%3E%3Ctext x=%2750%27 y=%2768%27 text-anchor=%27middle%27 font-size=%2752%27 font-weight=%27bold%27 fill=%27%23a07800%27 font-family=%27sans-serif%27%3EK%3C/text%3E%3C/svg%3E', sizes: '192x192', type: 'image/svg+xml' }
    ]
  });
});

// Public loan request form
app.get('/loan/:token', (req, res) => {
  const loanReq = db.getLoanRequest(req.params.token);
  if (!loanReq) {
    return res.status(404).send(`<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Not Found</title><style>body{font-family:-apple-system,sans-serif;background:#0f172a;color:#e2e8f0;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}div{text-align:center;padding:40px}h1{color:#ffd700}</style></head><body><div><h1>\u{1FA99} Kassets</h1><p style="color:#94a3b8">This loan request link is invalid or has expired.</p></div></body></html>`);
  }
  const asset = db.getAsset(loanReq.asset_id);
  const esc = (s) => (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  const filled = loanReq.ship_to;
  res.send(`<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Shipping Info — Kassets</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Ccircle cx='50' cy='50' r='48' fill='%23ffd700' stroke='%23d4a000' stroke-width='4'/%3E%3Ctext x='50' y='68' text-anchor='middle' font-size='52' font-weight='bold' fill='%23a07800' font-family='sans-serif'%3EK%3C/text%3E%3C/svg%3E" />
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#0f172a;color:#e2e8f0;min-height:100vh;padding:20px}
.card{background:rgba(30,41,59,0.8);border:1px solid rgba(148,163,184,0.15);border-radius:20px;max-width:500px;margin:0 auto;overflow:hidden}
.header{background:linear-gradient(135deg,#1e293b,#0f172a);padding:24px;text-align:center;border-bottom:1px solid rgba(148,163,184,0.1)}
.header h1{color:#ffd700;font-size:14px;letter-spacing:2px;text-transform:uppercase;margin-bottom:4px}
.body{padding:24px}
.field{margin-bottom:16px}
.field label{display:block;margin-bottom:6px;font-size:13px;color:#94a3b8}
.field input,.field select{width:100%;padding:12px;background:rgba(15,23,42,0.8);border:1px solid rgba(148,163,184,0.2);border-radius:10px;color:#e2e8f0;font-size:15px;outline:none}
.field input:focus{border-color:#ffd700}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.row3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px}
.submit-btn{width:100%;padding:14px;background:linear-gradient(135deg,#ffd700,#d4a000);color:#0f172a;border:none;border-radius:12px;font-size:16px;font-weight:700;cursor:pointer;margin-top:8px}
.submit-btn:disabled{opacity:0.5}
.success{text-align:center;padding:40px 24px;color:#4ade80}
.footer{padding:16px 24px;text-align:center;font-size:11px;color:#475569;border-top:1px solid rgba(148,163,184,0.08)}
</style></head><body>
<div class="card">
  <div class="header"><h1>\u{1FA99} Kassets</h1><p style="font-size:11px;color:#64748b">${loanReq.include_package ? 'Module Service' : 'Equipment Loan'} — Shipping Information</p></div>
  ${loanReq.status === 'ready' ? `<div class="success"><p style="font-size:48px;margin-bottom:16px">✅</p><h2>Information Received</h2><p style="color:#94a3b8;margin-top:8px">Your shipping details have been submitted. We'll ship your equipment soon!</p></div>` : `
  <div class="body">
    <p style="margin-bottom:20px;color:#94a3b8;font-size:14px">Please provide your shipping address for: <strong style="color:#e2e8f0">${esc(asset?.name || 'Equipment')}</strong></p>
    <form id="loan-form" onsubmit="submitForm(event)">
      <div class="row">
        <div class="field"><label>Email *</label><input name="email" type="email" required placeholder="email@example.com" /></div>
        <div class="field"><label>Phone *</label><input name="phone" type="tel" required placeholder="(555) 123-4567" /></div>
      </div>
      <div class="row">
        <div class="field"><label>Name *</label><input name="name" required placeholder="Full Name" /></div>
        <div class="field"><label>Company *</label><input name="company" required placeholder="Company Name" /></div>
      </div>
      <div class="field"><label>Address *</label><input name="address" required placeholder="Street Address" /></div>
      <div class="field"><label>Apt / Unit / Suite (optional)</label><input name="address2" placeholder="Apt, Suite, Unit, etc." /></div>
      <div class="row3">
        <div class="field"><label>City *</label><input name="city" required placeholder="City" /></div>
        <div class="field"><label>State *</label><input name="state" required placeholder="State" /></div>
        <div class="field"><label>ZIP *</label><input name="zipcode" required placeholder="ZIP Code" /></div>
      </div>
      <div class="field"><label>Country</label><select name="country"><option value="United States">United States</option><option value="Canada">Canada</option></select></div>
      ${loanReq.include_package ? `
      <p style="margin:16px 0 12px;color:#94a3b8;font-size:13px;border-top:1px solid rgba(148,163,184,0.1);padding-top:16px">📦 Package Information</p>
      <div class="row3">
        <div class="field"><label>Length (in)</label><input name="pkg_length" type="number" min="0" placeholder="L" /></div>
        <div class="field"><label>Width (in)</label><input name="pkg_width" type="number" min="0" placeholder="W" /></div>
        <div class="field"><label>Height (in)</label><input name="pkg_height" type="number" min="0" placeholder="H" /></div>
      </div>
      <div class="row">
        <div class="field"><label>Approximate Weight (lbs)</label><input name="pkg_weight_lbs" type="number" min="0" placeholder="Pounds" /></div>
        <div class="field"><label>Oz</label><input name="pkg_weight_oz" type="number" min="0" placeholder="Ounces" /></div>
      </div>
      <p style="font-size:11px;color:#64748b;margin-top:-8px">If you don't have a scale, an approximate weight is fine.</p>` : ''}
      <button type="submit" class="submit-btn" id="submit-btn">Send Shipping Info</button>
      <p id="error-msg" style="color:#f87171;margin-top:12px;text-align:center;display:none"></p>
    </form>
  </div>`}
  <div class="footer">Managed by Kassets — kassets.app</div>
</div>
<script>
async function submitForm(e){
  e.preventDefault();
  var btn=document.getElementById('submit-btn');
  btn.disabled=true;btn.textContent='Sending...';
  var fd=new FormData(e.target);
  var data={};fd.forEach(function(v,k){data[k]=v;});
  try{
    var r=await fetch('/api/public/loan-request/${loanReq.token}',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    var d=await r.json();
    if(!r.ok){throw new Error(d.error||'Failed');}
    document.querySelector('.body').innerHTML='<div class="success"><p style="font-size:48px;margin-bottom:16px">✅</p><h2>Information Sent!</h2><p style="color:#94a3b8;margin-top:8px">Your shipping details have been submitted. We\\'ll ship your equipment soon!</p></div>';
  }catch(err){
    var em=document.getElementById('error-msg');em.textContent=err.message;em.style.display='block';
    btn.disabled=false;btn.textContent='Send Shipping Info';
  }
}
</script>
</body></html>`);
});

// Public QR code asset page (with optional PIN gate)
app.get('/qr/:code', (req, res) => {
  const asset = db.getAssetByQrCode(req.params.code);
  if (!asset) {
    return res.status(404).send(`<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Asset Not Found</title><style>body{font-family:-apple-system,sans-serif;background:#0f172a;color:#e2e8f0;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}div{text-align:center;padding:40px}h1{color:#ffd700;margin-bottom:16px}p{color:#94a3b8}</style></head><body><div><h1>\u{1FA99} Kassets</h1><p>This QR code is not assigned to any asset.</p><p style="margin-top:20px;font-size:13px">Code: ${req.params.code}</p></div></body></html>`);
  }

  // PIN required unless admin has explicitly unlocked this asset
  const pinRequired = !asset.qr_public;
  const qrCode = req.params.code;
  const photosHtml = (asset.photos || []).map(p => `<img src="/api/public/photo/${p.id}" style="width:100%;max-width:400px;border-radius:12px;margin-bottom:12px" />`).join('');
  const esc = (s) => (s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');

  const pinGateHtml = pinRequired ? `
  <div class="pin-gate" id="pin-gate">
    <p style="color:#94a3b8;margin-bottom:20px;font-size:15px">\u{1F510} Enter PIN to view asset</p>
    <input type="tel" class="pin-input" id="pin-input" maxlength="4" pattern="[0-9]*" inputmode="numeric" autofocus placeholder="····" />
    <br><button class="pin-btn" onclick="verifyPin()">Unlock</button>
    <p class="pin-error" id="pin-error" style="display:none"></p>
  </div>` : '';

  const pinScript = pinRequired ? `<script>
var pinInput=document.getElementById('pin-input');
pinInput.addEventListener('keyup',function(e){if(e.key==='Enter')verifyPin()});
async function verifyPin(){
  var pin=pinInput.value;
  if(pin.length!==4){showError('Enter 4-digit PIN');return}
  try{
    var r=await fetch('/api/public/verify-pin',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({qrCode:'${qrCode}',pin:pin})});
    var d=await r.json();
    if(r.ok&&d.verified){document.getElementById('pin-gate').style.display='none';document.getElementById('asset-content').style.display='block'}
    else{showError(d.error||'Invalid PIN');pinInput.value='';pinInput.focus()}
  }catch(e){showError('Connection error')}
}
function showError(m){var el=document.getElementById('pin-error');el.textContent=m;el.style.display='block';setTimeout(function(){el.style.display='none'},3000)}
</script>` : '';

  res.send(`<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(asset.name)} — Kassets</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Ccircle cx='50' cy='50' r='48' fill='%23ffd700' stroke='%23d4a000' stroke-width='4'/%3E%3Ctext x='50' y='68' text-anchor='middle' font-size='52' font-weight='bold' fill='%23a07800' font-family='sans-serif'%3EK%3C/text%3E%3C/svg%3E" />
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#0f172a;color:#e2e8f0;min-height:100vh;padding:20px}
.card{background:rgba(30,41,59,0.8);border:1px solid rgba(148,163,184,0.15);border-radius:20px;max-width:500px;margin:0 auto;overflow:hidden}
.header{background:linear-gradient(135deg,#1e293b,#0f172a);padding:24px;text-align:center;border-bottom:1px solid rgba(148,163,184,0.1)}
.header h1{color:#ffd700;font-size:14px;letter-spacing:2px;text-transform:uppercase;margin-bottom:4px}
.body{padding:24px}
.name{font-size:22px;font-weight:700;margin-bottom:16px}
.field{display:flex;justify-content:space-between;padding:12px 0;border-bottom:1px solid rgba(148,163,184,0.08);font-size:14px}
.field .label{color:#64748b}
.field .value{color:#e2e8f0;font-weight:500;text-align:right}
.badge{display:inline-block;padding:4px 12px;border-radius:20px;font-size:12px;font-weight:500}
.cat{background:rgba(59,130,246,0.2);color:#60a5fa}
.loc{background:rgba(34,197,94,0.2);color:#4ade80}
.photos{padding:24px;text-align:center}
.photos img{display:block;margin:0 auto 12px}
.footer{padding:16px 24px;text-align:center;font-size:11px;color:#475569;border-top:1px solid rgba(148,163,184,0.08)}
.pin-gate{padding:40px 24px;text-align:center}
.pin-input{background:rgba(15,23,42,0.8);border:2px solid rgba(148,163,184,0.2);border-radius:12px;color:#e2e8f0;font-size:28px;text-align:center;letter-spacing:12px;width:160px;padding:12px;font-family:monospace;outline:none}
.pin-input:focus{border-color:#ffd700}
.pin-btn{background:linear-gradient(135deg,#ffd700,#d4a000);color:#0f172a;border:none;padding:12px 32px;border-radius:10px;font-weight:700;font-size:15px;cursor:pointer;margin-top:16px}
.pin-error{color:#f87171;font-size:13px;margin-top:12px}
</style></head><body>
<div class="card">
  <div class="header"><h1>\u{1FA99} Kassets</h1><p style="font-size:11px;color:#64748b">Asset Management</p></div>
  ${pinGateHtml}
  <div id="asset-content" style="${pinRequired ? 'display:none' : ''}">
    <div class="body">
      <div class="name">${esc(asset.name)}</div>
      <div style="display:flex;gap:8px;margin-bottom:20px;flex-wrap:wrap">
        <span class="badge cat">${esc(asset.category) || 'Uncategorized'}</span>
        <span class="badge loc">${esc(asset.location_name) || 'Unknown'}</span>
      </div>
      ${asset.serial_number ? `<div class="field"><span class="label">Serial Number</span><span class="value">${esc(asset.serial_number)}</span></div>` : ''}
      ${asset.part_number ? `<div class="field"><span class="label">Part Number</span><span class="value">${esc(asset.part_number)}</span></div>` : ''}
      <div class="field"><span class="label">Quantity</span><span class="value">${asset.quantity}</span></div>
      ${asset.description ? `<div class="field" style="flex-direction:column;gap:8px"><span class="label">Description</span><span class="value" style="text-align:left;color:#94a3b8">${esc(asset.description)}</span></div>` : ''}
    </div>
    ${photosHtml ? `<div class="photos">${photosHtml}</div>` : ''}
  </div>
  <div class="footer">Managed by Kassets — kassets.app</div>
</div>
${pinScript}
</body></html>`);
});

// Download PirateShip bot (master_admin only)
app.get('/api/download-bot', (req, res) => {
  try {
    const token = req.headers.authorization?.replace('Bearer ', '') || req.query.token;
    if (!token) return res.status(401).json({ error: 'Auth required' });
    const JWT_SECRET = process.env.JWT_SECRET || 'kassets-secret-key';
    const decoded = jwt.verify(token, JWT_SECRET);
    if (decoded.role !== 'master_admin' && decoded.role !== 'super_admin') return res.status(403).json({ error: 'Master admin only' });

    const zipPath = path.join(__dirname, '../pirateship-bot.zip');
    if (!fs.existsSync(zipPath)) return res.status(404).json({ error: 'Bot zip not found' });

    res.setHeader('Content-Type', 'application/zip');
    res.setHeader('Content-Disposition', 'attachment; filename=kassets-pirateship-bot.zip');
    fs.createReadStream(zipPath).pipe(res);
  } catch (e) {
    if (!res.headersSent) res.status(500).json({ error: e.message });
  }
});

// Serve the React app (embedded as a single HTML file)
app.get('/', (req, res) => {
  res.sendFile(path.join(__dirname, '../client/index.html'));
});

app.get('*', (req, res) => {
  res.sendFile(path.join(__dirname, '../client/index.html'));
});

app.listen(PORT, '0.0.0.0', () => {
  console.log(`
╔════════════════════════════════════════════════════════════╗
║                                                            ║
║   \u{1FA99}  KASSETS — Multi-Company Asset Management             ║
║   \u{1F310}  https://kassets.app                                  ║
║                                                            ║
║   Local:   http://localhost:${PORT}                            ║
║                                                            ║
╚════════════════════════════════════════════════════════════╝
  `);
});
