const express = require('express');
const bcrypt = require('bcryptjs');
const jwt = require('jsonwebtoken');
const path = require('path');
const { auth, isSuperAdmin, isMasterAdmin, isAdmin, canEdit, sameCompany } = require('./middleware/auth');

const JWT_SECRET = process.env.JWT_SECRET || 'kassets-secret-key';
if (JWT_SECRET === 'kassets-secret-key') console.warn('⚠️  Using default JWT secret! Set JWT_SECRET env var for production.');

// ========== RATE LIMITING ==========
const loginAttempts = {};
const RATE_LIMIT_WINDOW = 15 * 60 * 1000;
const MAX_ATTEMPTS = 10;

// Rate limit check is done inline in the login route
// Only FAILED attempts are counted; successful login clears the counter

setInterval(() => {
  const now = Date.now();
  for (const ip of Object.keys(loginAttempts)) {
    loginAttempts[ip] = loginAttempts[ip].filter(t => now - t < RATE_LIMIT_WINDOW);
    if (loginAttempts[ip].length === 0) delete loginAttempts[ip];
  }
}, 5 * 60 * 1000);

// ========== INPUT HELPERS ==========
function sanitizeStr(val, maxLen = 500) {
  if (typeof val !== 'string') return '';
  return val.trim().slice(0, maxLen);
}

function sanitizeNum(val, fallback = 0) {
  const n = parseFloat(val);
  return isNaN(n) ? fallback : n;
}

const MIN_PASSWORD_LENGTH = 6;

module.exports = (db) => {
  const router = express.Router();

  // Helper: get the effective company ID for the current user
  const getCompanyId = (req) => {
    if (req.user.role === 'super_admin') {
      // Super admin can specify a company via query param or header
      return parseInt(req.query.companyId) || parseInt(req.headers['x-company-id']) || null;
    }
    return req.user.companyId;
  };

  // ========== AUTH ==========
  router.post('/auth/login', (req, res) => {
    try {
      const ip = req.headers['x-forwarded-for']?.split(',')[0]?.trim() || req.ip || req.connection?.remoteAddress || 'unknown';
      // Check rate limit BEFORE attempting login
      const now = Date.now();
      if (!loginAttempts[ip]) loginAttempts[ip] = [];
      loginAttempts[ip] = loginAttempts[ip].filter(t => now - t < RATE_LIMIT_WINDOW);
      if (loginAttempts[ip].length >= MAX_ATTEMPTS) {
        return res.status(429).json({ error: 'Too many failed login attempts. Try again in 15 minutes.' });
      }
      const { username, password } = req.body;
      if (!username || !password) return res.status(400).json({ error: 'Username and password required' });
      const cleanUsername = sanitizeStr(username, 100).toLowerCase().trim();
      const user = db.getUser(cleanUsername);
      if (!user) {
        console.log('[LOGIN DEBUG] User not found:', cleanUsername);
        loginAttempts[ip].push(now);
        return res.status(401).json({ error: 'Invalid credentials' });
      }
      if (!bcrypt.compareSync(password, user.password)) {
        console.log('[LOGIN DEBUG] Password mismatch for:', cleanUsername, 'hash starts:', user.password?.substring(0, 10));
        loginAttempts[ip].push(now);
        return res.status(401).json({ error: 'Invalid credentials' });
      }
      // Success — clear failed attempts for this IP
      delete loginAttempts[ip];
      
      // Check if company is active (for non-super admins)
      if (user.company_id) {
        const company = db.getCompany(user.company_id);
        if (!company || !company.is_active) {
          return res.status(401).json({ error: 'Company account is inactive' });
        }
      }
      
      const tokenPayload = {
        id: user.id,
        username: user.username,
        role: user.role,
        displayName: user.display_name,
        companyId: user.company_id
      };
      
      const token = jwt.sign(tokenPayload, JWT_SECRET, { expiresIn: '7d' });
      
      const company = user.company_id ? db.getCompany(user.company_id) : null;
      
      res.json({
        token,
        user: {
          id: user.id,
          username: user.username,
          displayName: user.display_name,
          role: user.role,
          companyId: user.company_id,
          companyName: company?.name || null
        }
      });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // PIN-based login
  router.post('/auth/pin-login', (req, res) => {
    try {
      const ip = req.headers['x-forwarded-for']?.split(',')[0]?.trim() || req.ip || req.connection?.remoteAddress || 'unknown';
      const now = Date.now();
      if (!loginAttempts[ip]) loginAttempts[ip] = [];
      loginAttempts[ip] = loginAttempts[ip].filter(t => now - t < RATE_LIMIT_WINDOW);
      if (loginAttempts[ip].length >= MAX_ATTEMPTS) {
        return res.status(429).json({ error: 'Too many failed attempts. Try again in 15 minutes.' });
      }
      const { pin } = req.body;
      if (!pin || !/^\d{4}$/.test(pin)) return res.status(400).json({ error: 'Enter a 4-digit PIN' });

      const matchedUser = db.getUserByPin(pin);
      if (!matchedUser) {
        loginAttempts[ip].push(now);
        return res.status(401).json({ error: 'Invalid PIN' });
      }

      delete loginAttempts[ip];

      if (matchedUser.company_id) {
        const company = db.getCompany(matchedUser.company_id);
        if (!company || !company.is_active) {
          return res.status(401).json({ error: 'Company account is inactive' });
        }
      }

      const tokenPayload = {
        id: matchedUser.id,
        username: matchedUser.username,
        role: matchedUser.role,
        displayName: matchedUser.display_name,
        companyId: matchedUser.company_id
      };

      const token = jwt.sign(tokenPayload, JWT_SECRET, { expiresIn: '7d' });
      const company = matchedUser.company_id ? db.getCompany(matchedUser.company_id) : null;

      res.json({
        token,
        user: {
          id: matchedUser.id,
          username: matchedUser.username,
          displayName: matchedUser.display_name,
          role: matchedUser.role,
          companyId: matchedUser.company_id,
          companyName: company?.name || null
        }
      });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.get('/auth/me', auth, (req, res) => {
    const user = db.getUserById(req.user.id);
    if (!user) return res.status(404).json({ error: 'User not found' });
    const company = user.company_id ? db.getCompany(user.company_id) : null;
    res.json({
      id: user.id,
      username: user.username,
      displayName: user.display_name,
      email: user.email,
      role: user.role,
      companyId: user.company_id,
      companyName: company?.name || null
    });
  });

  router.post('/auth/change-password', auth, (req, res) => {
    try {
      const { currentPassword, newPassword } = req.body;
      if (!newPassword || newPassword.length < MIN_PASSWORD_LENGTH) {
        return res.status(400).json({ error: `Password must be at least ${MIN_PASSWORD_LENGTH} characters` });
      }
      const user = db.getUserById(req.user.id);
      if (!user || !bcrypt.compareSync(currentPassword, user.password)) {
        return res.status(400).json({ error: 'Wrong current password' });
      }
      db.updateUser(req.user.id, { password: bcrypt.hashSync(newPassword, 10) });
      res.json({ message: 'Password changed' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== SUPER ADMIN: COMPANIES ==========
  router.get('/companies', auth, isSuperAdmin, (req, res) => {
    const companies = db.getCompanies().map(c => ({
      ...c,
      stats: db.getCompanyStats(c.id)
    }));
    res.json(companies);
  });

  router.post('/companies', auth, isSuperAdmin, (req, res) => {
    try {
      const { name, address, phone, email } = req.body;
      if (!name) return res.status(400).json({ error: 'Company name required' });
      const company = db.createCompany({ name, address, phone, email });
      res.json(company);
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.put('/companies/:id', auth, isSuperAdmin, (req, res) => {
    try {
      const { name, address, phone, email, is_active, compress_photos } = req.body;
      db.updateCompany(parseInt(req.params.id), { name, address, phone, email, is_active, compress_photos });
      res.json({ message: 'Updated' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.delete('/companies/:id', auth, isSuperAdmin, (req, res) => {
    try {
      db.deleteCompany(parseInt(req.params.id));
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(400).json({ error: e.message });
    }
  });

  // ========== SUPER ADMIN: CREATE MASTER ADMINS ==========
  router.post('/companies/:id/master-admin', auth, isSuperAdmin, (req, res) => {
    try {
      const companyId = parseInt(req.params.id);
      const company = db.getCompany(companyId);
      if (!company) return res.status(404).json({ error: 'Company not found' });

      const { username, password, displayName, email } = req.body;
      if (!username || !password) return res.status(400).json({ error: 'Username and password required' });
      if (password.length < MIN_PASSWORD_LENGTH) return res.status(400).json({ error: `Password must be at least ${MIN_PASSWORD_LENGTH} characters` });

      const user = db.createUser({
        username: sanitizeStr(username, 50).toLowerCase().replace(/[^a-z0-9._-]/g, ''),
        password: bcrypt.hashSync(password, 10),
        display_name: sanitizeStr(displayName || username, 100),
        email: sanitizeStr(email || '', 200),
        role: 'master_admin',
        company_id: companyId,
        is_active: 1
      });

      res.json({ id: user.id });
    } catch (e) {
      res.status(400).json({ error: e.message });
    }
  });

  // Super admin: view all users across all companies
  router.get('/all-users', auth, isSuperAdmin, (req, res) => {
    const users = db.getAllUsers().map(u => ({
      ...u,
      company_name: u.company_id ? db.getCompany(u.company_id)?.name || 'Unknown' : 'Platform'
    }));
    res.json(users);
  });

  // Super admin: delete a user from a specific company
  router.delete('/companies/:companyId/users/:userId', auth, isSuperAdmin, (req, res) => {
    try {
      const userId = parseInt(req.params.userId);
      const targetUser = db.getUserById(userId);
      if (!targetUser) return res.status(404).json({ error: 'User not found' });
      if (targetUser.role === 'super_admin') return res.status(403).json({ error: 'Cannot delete a super admin' });
      db.deleteUser(userId);
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // Super admin: view a specific company's data
  router.get('/companies/:id/overview', auth, isSuperAdmin, (req, res) => {
    try {
      const companyId = parseInt(req.params.id);
      const company = db.getCompany(companyId);
      if (!company) return res.status(404).json({ error: 'Company not found' });

      const stats = db.getCompanyStats(companyId);
      const users = db.getUsers(companyId);
      const locations = db.getLocations(companyId);
      const categories = db.getCategories(companyId);
      const assets = db.getAssets(companyId);

      res.json({ company, stats, users, locations, categories, assets });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== USERS (company-scoped) ==========
  router.get('/users', auth, isAdmin, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json(db.getAllUsers());
    res.json(db.getUsers(companyId));
  });

  router.post('/users', auth, isAdmin, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });

      const { username, password, displayName, email, role } = req.body;
      if (!username || !password) return res.status(400).json({ error: 'Username and password required' });
      if (password.length < MIN_PASSWORD_LENGTH) return res.status(400).json({ error: `Password must be at least ${MIN_PASSWORD_LENGTH} characters` });
      const cleanUsername = sanitizeStr(username, 50).toLowerCase().replace(/[^a-z0-9._-]/g, '');
      if (cleanUsername.length < 3) return res.status(400).json({ error: 'Username must be at least 3 characters (letters, numbers, ._-)' });

      // Validate role hierarchy
      const allowedRoles = { master_admin: ['admin', 'editor', 'viewer'], admin: ['editor', 'viewer'] };
      const creatorAllowed = allowedRoles[req.user.role] || [];
      
      // Super admin can create any role
      if (req.user.role === 'super_admin') {
        // allow anything
      } else if (req.user.role === 'master_admin') {
        if (!['master_admin', 'admin', 'editor', 'viewer'].includes(role)) {
          return res.status(403).json({ error: 'Master admins can create master_admin, admin, editor, or viewer roles' });
        }
      } else if (req.user.role === 'admin') {
        if (!['editor', 'viewer'].includes(role)) {
          return res.status(403).json({ error: 'Admins can only create editor or viewer roles' });
        }
      }

      const user = db.createUser({
        username: cleanUsername,
        password: bcrypt.hashSync(password, 10),
        display_name: sanitizeStr(displayName || username, 100),
        email: sanitizeStr(email || '', 200),
        role: role || 'viewer',
        company_id: companyId,
        is_active: 1
      });
      res.json({ id: user.id });
    } catch (e) {
      res.status(400).json({ error: e.message });
    }
  });

  router.put('/users/:id', auth, isAdmin, (req, res) => {
    try {
      const targetUser = db.getUserById(parseInt(req.params.id));
      if (!targetUser) return res.status(404).json({ error: 'User not found' });

      // Ensure same company (unless super admin)
      if (req.user.role !== 'super_admin' && targetUser.company_id !== req.user.companyId) {
        return res.status(403).json({ error: 'Cannot edit users from another company' });
      }

      // Can't edit someone of higher role (unless super admin); master admins can edit peers
      const roleHierarchy = { super_admin: 5, master_admin: 4, admin: 3, editor: 2, viewer: 1 };
      if (req.user.role !== 'super_admin') {
        if (req.user.role === 'master_admin') {
          if (roleHierarchy[targetUser.role] > roleHierarchy[req.user.role]) {
            return res.status(403).json({ error: 'Cannot edit a user with a higher role' });
          }
        } else if (roleHierarchy[targetUser.role] >= roleHierarchy[req.user.role]) {
          return res.status(403).json({ error: 'Cannot edit a user with equal or higher role' });
        }
      }

      const { displayName, email, role, isActive } = req.body;
      
      // Validate role change
      if (role) {
        if (req.user.role === 'master_admin' && !['master_admin', 'admin', 'editor', 'viewer'].includes(role)) {
          return res.status(403).json({ error: 'Invalid role for master admin to assign' });
        }
        if (req.user.role === 'admin' && !['editor', 'viewer'].includes(role)) {
          return res.status(403).json({ error: 'Invalid role for admin to assign' });
        }
      }

      const { qrPin } = req.body;
      const updateData = {
        display_name: displayName,
        email,
        role: role || targetUser.role,
        is_active: isActive !== undefined ? (isActive ? 1 : 0) : targetUser.is_active
      };
      if (qrPin !== undefined) {
        if (qrPin && !/^\d{4}$/.test(qrPin)) return res.status(400).json({ error: 'QR PIN must be exactly 4 digits' });
        updateData.qr_pin = qrPin || null;
      }
      db.updateUser(parseInt(req.params.id), updateData);
      res.json({ message: 'Updated' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.post('/users/:id/reset-password', auth, isAdmin, (req, res) => {
    try {
      const targetUser = db.getUserById(parseInt(req.params.id));
      if (!targetUser) return res.status(404).json({ error: 'User not found' });
      
      if (req.user.role !== 'super_admin' && targetUser.company_id !== req.user.companyId) {
        return res.status(403).json({ error: 'Cannot reset password for user from another company' });
      }

      db.updateUser(parseInt(req.params.id), { password: bcrypt.hashSync(req.body.newPassword, 10) });
      res.json({ message: 'Password reset' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.delete('/users/:id', auth, isAdmin, (req, res) => {
    try {
      if (parseInt(req.params.id) === req.user.id) return res.status(400).json({ error: 'Cannot delete yourself' });
      
      const targetUser = db.getUserById(parseInt(req.params.id));
      if (!targetUser) return res.status(404).json({ error: 'User not found' });
      
      if (req.user.role !== 'super_admin' && targetUser.company_id !== req.user.companyId) {
        return res.status(403).json({ error: 'Cannot delete user from another company' });
      }

      const roleHierarchy = { super_admin: 5, master_admin: 4, admin: 3, editor: 2, viewer: 1 };
      
      // Super admin can delete anyone except other super admins
      if (req.user.role === 'super_admin') {
        if (targetUser.role === 'super_admin') {
          return res.status(403).json({ error: 'Cannot delete another super admin' });
        }
      } else if (req.user.role === 'master_admin') {
        // Master admins can delete other master admins (same company) and below
        if (roleHierarchy[targetUser.role] > roleHierarchy[req.user.role]) {
          return res.status(403).json({ error: 'Cannot delete a user with a higher role' });
        }
      } else {
        // Admins can only delete lower roles
        if (roleHierarchy[targetUser.role] >= roleHierarchy[req.user.role]) {
          return res.status(403).json({ error: 'Cannot delete a user with equal or higher role' });
        }
      }

      db.deleteUser(parseInt(req.params.id));
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== SETTINGS (company-scoped) ==========
  // ========== BOT HEARTBEAT + JOB QUEUE ==========
  const botHeartbeats = {}; // companyId -> { lastSeen, browser, version }
  const botJobs = {};       // companyId -> { id, ship_to, package, status, result, created }
  const botJobResults = {}; // jobId -> { success, message/error }
  const botResetRequests = {}; // companyId -> true (pending reset)

  // Bot heartbeat — also delivers pending jobs
  router.post('/bot/heartbeat', (req, res) => {
    const secret = req.body && req.body.secret;
    if (!secret) return res.status(400).json({ error: 'Missing secret' });
    const companies = db.getCompanies();
    let matchedCompanyId = null;
    for (const c of companies) {
      const settings = db.getSettings(c.id);
      if (settings.bot_secret && settings.bot_secret === secret) {
        botHeartbeats[c.id] = { lastSeen: Date.now(), browser: req.body.browser !== false, version: req.body.version || null };
        matchedCompanyId = c.id;
      }
    }
    if (!matchedCompanyId) return res.status(401).json({ error: 'Invalid secret' });

    // Check for pending reset command
    if (botResetRequests[matchedCompanyId]) {
      delete botResetRequests[matchedCompanyId];
      return res.json({ ok: true, command: 'reset' });
    }

    // Check for pending job and deliver it
    const job = botJobs[matchedCompanyId];
    if (job && job.status === 'pending') {
      job.status = 'processing';
      const jobData = { id: job.id, ship_to: job.ship_to, package: job.package };
      if (job.type === 'return') { jobData.type = 'return'; jobData.ship_from = job.ship_from; }
      return res.json({ ok: true, job: jobData });
    }

    // Bot reporting a job result
    if (req.body.job_result) {
      const jr = req.body.job_result;
      botJobResults[jr.id] = { success: jr.success, message: jr.message, error: jr.error };
      if (botJobs[matchedCompanyId] && botJobs[matchedCompanyId].id === jr.id) {
        botJobs[matchedCompanyId].status = 'done';
      }
    }

    res.json({ ok: true });
  });

  // Frontend submits a label job (goes through server, not direct to bot)
  router.post('/bot/create-label', auth, canEdit, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.status(400).json({ error: 'Company context required' });
    const hb = botHeartbeats[companyId];
    if (!hb || Date.now() - hb.lastSeen > 60000) {
      return res.status(503).json({ error: 'Bot is offline. Start the bot and try again.' });
    }
    const jobId = 'job_' + Date.now() + '_' + Math.random().toString(36).substr(2, 6);
    botJobs[companyId] = {
      id: jobId,
      ship_to: req.body.ship_to,
      package: req.body.package,
      status: 'pending',
      created: Date.now()
    };
    res.json({ queued: true, jobId });
  });

  // Create a RETURN label (ship FROM client, TO return address)
  router.post('/bot/create-return-label', auth, canEdit, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.status(400).json({ error: 'Company context required' });
    const hb = botHeartbeats[companyId];
    if (!hb || Date.now() - hb.lastSeen > 60000) {
      return res.status(503).json({ error: 'Bot is offline. Start the bot and try again.' });
    }
    const settings = db.getSettings(companyId);
    if (!settings.return_address) {
      return res.status(400).json({ error: 'Return address not configured. Set it in Settings → PirateShip Bot.' });
    }
    const jobId = 'job_' + Date.now() + '_' + Math.random().toString(36).substr(2, 6);
    botJobs[companyId] = {
      id: jobId,
      type: 'return',
      ship_to: settings.return_address,  // Ship TO = your return address
      ship_from: req.body.ship_from,     // Ship FROM = client's address
      package: req.body.package,
      status: 'pending',
      created: Date.now()
    };
    res.json({ queued: true, jobId });
  });

  // Admin resets the bot (kills Chrome, reopens)
  router.post('/bot/reset', auth, (req, res) => {
    if (req.user.role !== 'master_admin' && req.user.role !== 'super_admin') {
      return res.status(403).json({ error: 'Admin only' });
    }
    const companyId = getCompanyId(req);
    if (!companyId) return res.status(400).json({ error: 'Company context required' });
    const hb = botHeartbeats[companyId];
    if (!hb || Date.now() - hb.lastSeen > 60000) {
      return res.status(503).json({ error: 'Bot is offline. Cannot send reset command.' });
    }
    botResetRequests[companyId] = true;
    res.json({ ok: true, message: 'Reset command sent. Bot will restart Chrome on next heartbeat.' });
  });

  // Frontend polls for job result
  router.get('/bot/job-status/:jobId', auth, (req, res) => {
    const result = botJobResults[req.params.jobId];
    if (result) {
      delete botJobResults[req.params.jobId]; // Clean up
      return res.json({ done: true, ...result });
    }
    res.json({ done: false });
  });

  router.get('/bot/health', auth, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.json({ status: 'offline', ready: false });
      const settings = db.getSettings(companyId) || {};
      // Bot communicates via heartbeat — check heartbeat data, not bot_url
      if (!settings.bot_secret && !settings.bot_url) return res.json({ status: 'offline', ready: false });
      const hb = botHeartbeats[companyId];
      const isAlive = hb && (Date.now() - hb.lastSeen < 60000);
      const browserOk = isAlive && hb.browser !== false;
      res.json({ status: browserOk ? 'ready' : (isAlive ? 'running' : 'offline'), ready: browserOk, browser: browserOk, botVersion: hb ? hb.version : null });
    } catch (e) {
      console.error('Bot health error:', e);
      res.json({ status: 'offline', ready: false, error: e.message });
    }
  });

  router.get('/settings', auth, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json({ company_name: 'KASSETS Platform' });
    const settings = db.getSettings(companyId);
    // Include company-level compress_photos setting (managed by super_admin)
    const company = db.getCompanies().find(c => c.id === companyId);
    if (company && company.compress_photos !== undefined) settings.compress_photos = company.compress_photos;
    res.json(settings);
  });

  router.put('/settings', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      const updates = {};
      // Only master_admin can change company name and default colors
      if (req.user.role === 'master_admin') {
        updates.company_name = req.body.companyName || '';
        if (req.body.brandColor) updates.brand_color = req.body.brandColor;
        if (req.body.bgColor1) updates.bg_color_1 = req.body.bgColor1;
        if (req.body.bgColor2) updates.bg_color_2 = req.body.bgColor2;
      }
      if (req.body.compressPhotos !== undefined) updates.compress_photos = req.body.compressPhotos;
      if (req.body.defaultShippingLocationId !== undefined) updates.default_shipping_location_id = req.body.defaultShippingLocationId ? parseInt(req.body.defaultShippingLocationId) : null;
      if (req.body.botUrl !== undefined) updates.bot_url = req.body.botUrl || null;
      if (req.body.botSecret !== undefined) updates.bot_secret = req.body.botSecret || null;
      if (req.body.returnAddress !== undefined) updates.return_address = req.body.returnAddress || null;
      db.updateSettings(companyId, updates);
      res.json({ message: 'Saved' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== LOCATIONS (company-scoped) ==========
  router.get('/locations', auth, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json([]);
    res.json(db.getLocations(companyId));
  });

  router.post('/locations', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      const loc = db.createLocation({ company_id: companyId, name: req.body.name, address: req.body.address || '', parent_id: req.body.parentId ? parseInt(req.body.parentId) : null });
      res.json({ id: loc.id });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.put('/locations/:id', auth, canEdit, (req, res) => {
    try {
      const locUpdate = { name: req.body.name, address: req.body.address, parent_id: req.body.parentId ? parseInt(req.body.parentId) : null };
      if (req.body.pinned !== undefined) locUpdate.pinned = req.body.pinned ? true : false;
      if (req.body.pinColor !== undefined) locUpdate.pin_color = req.body.pinColor || null;
      if (req.body.pinOrder !== undefined) locUpdate.pin_order = parseInt(req.body.pinOrder) || 0;
      db.updateLocation(parseInt(req.params.id), locUpdate);
      res.json({ message: 'Updated' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.delete('/locations/:id', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      const loc = db.getLocation(parseInt(req.params.id));
      db.deleteLocation(parseInt(req.params.id));
      if (companyId && loc) db.addAuditLog(companyId, 'deleted', 'location', loc.name, req.user.displayName || req.user.username);
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(400).json({ error: e.message });
    }
  });

  // ========== CATEGORIES (company-scoped) ==========
  router.get('/categories', auth, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json([]);
    res.json(db.getCategories(companyId));
  });

  router.post('/categories', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      const cat = db.createCategory(companyId, req.body.name);
      res.json({ id: cat.id });
    } catch (e) {
      res.status(400).json({ error: e.message });
    }
  });

  router.post('/categories/rename', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      const { oldName, newName } = req.body;
      db.renameCategory(companyId, oldName, newName);
      res.json({ message: 'Category renamed' });
    } catch (e) {
      res.status(400).json({ error: e.message });
    }
  });

  router.delete('/categories/:id', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      const cats = db.getCategories(companyId);
      const cat = cats.find(c => c.id === parseInt(req.params.id));
      db.deleteCategory(parseInt(req.params.id), companyId);
      if (cat) db.addAuditLog(companyId, 'deleted', 'category', cat.name, req.user.displayName || req.user.username);
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(400).json({ error: e.message });
    }
  });

  // ========== ASSETS (company-scoped) ==========
  router.get('/assets', auth, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json([]);
    const assets = db.getAssets(companyId);
    // Attach shipping contact info (phone, email, name, company) from active loan requests for search
    for (const a of assets) {
      const lrs = db.getLoanRequestsForAsset(a.id, companyId);
      const ready = lrs.find(r => r.status === 'ready' && r.ship_to);
      if (ready && ready.ship_to) {
        a.shipContact = { name: ready.ship_to.name, company: ready.ship_to.company, phone: ready.ship_to.phone, email: ready.ship_to.email };
      }
    }
    res.json(assets);
  });

  // Search assets by serial number for linking
  router.get('/assets/search', auth, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json([]);
    const q = (req.query.q || '').toLowerCase().trim();
    if (!q) return res.json([]);
    const all = db.getAssets(companyId);
    const matches = all.filter(a =>
      (a.serial_number && a.serial_number.toLowerCase().includes(q)) ||
      (a.name && a.name.toLowerCase().includes(q))
    ).slice(0, 10).map(a => ({ id: a.id, name: a.name, serial_number: a.serial_number, category: a.category, location_name: a.location_name }));
    res.json(matches);
  });

  router.post('/assets', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });

      const { name, category, serialNumber, partNumber, description, purchaseDate, purchaseCost, currentValue, quantity, depreciationRate, locationId, qrCode, qrPublic } = req.body;
      if (!name || !sanitizeStr(name).length) return res.status(400).json({ error: 'Asset name required' });
      const asset = db.createAsset({
        company_id: companyId,
        name: sanitizeStr(name, 200),
        category: sanitizeStr(category || 'Other', 100),
        serial_number: sanitizeStr(serialNumber || '', 100),
        part_number: sanitizeStr(partNumber || '', 100),
        description: sanitizeStr(description || '', 2000),
        purchase_date: sanitizeStr(purchaseDate || '', 20),
        purchase_cost: sanitizeNum(purchaseCost),
        current_value: sanitizeNum(currentValue) || sanitizeNum(purchaseCost),
        quantity: parseInt(quantity) >= 0 ? parseInt(quantity) : 1,
        depreciation_rate: sanitizeNum(depreciationRate, 10),
        location_id: locationId ? parseInt(locationId) : null,
        qr_code: sanitizeStr(qrCode || '', 50),
        qr_public: qrPublic ? true : false
      });
      const full = db.getAsset(asset.id);
      res.json(full || { id: asset.id });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.put('/assets/:id', auth, canEdit, (req, res) => {
    try {
      const { name, category, serialNumber, partNumber, description, purchaseDate, purchaseCost, currentValue, quantity, depreciationRate, locationId, qrCode, qrPublic, linkedAssetIds, outboundTracking, returnTracking, pkgLength, pkgWidth, pkgHeight, pkgWeightLbs, pkgWeightOz } = req.body;
      const assetId = parseInt(req.params.id);
      const existing = db.getAsset(assetId);

      // If outbound tracking is being added and no explicit location change, check for default shipping location
      let newLocId = locationId ? parseInt(locationId) : null;
      const outboundChanged = outboundTracking && outboundTracking.trim() && (!existing.outbound_tracking || existing.outbound_tracking !== outboundTracking.trim());
      if (outboundChanged && existing && parseInt(existing.location_id || 0) === newLocId) {
        // Check if company has a default shipping location
        const companyId = getCompanyId(req);
        if (companyId) {
          const settings = db.getSettings(companyId);
          if (settings.default_shipping_location_id) {
            newLocId = parseInt(settings.default_shipping_location_id);
          }
        }
      }

      // Check if location changed — if so, move linked assets too
      const locationChanged = existing && newLocId !== null && parseInt(existing.location_id || 0) !== newLocId;

      const userName = req.user.displayName || req.user.username;
      const companyId = getCompanyId(req);
      const getLocName = (id) => { if (!id || !companyId) return 'Unknown'; const l = db.getLocation(id); return l?.name || 'Unknown'; };

      // Detect if moving AWAY from shipping location (check in) — clear tracking
      const shippingLocId = companyId ? (db.getSettings(companyId).default_shipping_location_id || null) : null;
      const wasAtShippingLoc = existing && shippingLocId && parseInt(existing.location_id) === parseInt(shippingLocId);
      const movingAway = wasAtShippingLoc && newLocId && parseInt(newLocId) !== parseInt(shippingLocId);

      let finalOutbound = outboundTracking !== undefined ? sanitizeStr(outboundTracking || '', 100) : undefined;
      let finalReturn = returnTracking !== undefined ? sanitizeStr(returnTracking || '', 100) : undefined;

      // If checking in (moving away from shipping loc), clear tracking
      if (movingAway) {
        finalOutbound = '';
        finalReturn = '';
      }

      db.updateAsset(assetId, {
        name: sanitizeStr(name, 200),
        category: sanitizeStr(category, 100),
        serial_number: sanitizeStr(serialNumber, 100),
        part_number: sanitizeStr(partNumber, 100),
        description: sanitizeStr(description, 2000),
        purchase_date: sanitizeStr(purchaseDate, 20),
        purchase_cost: sanitizeNum(purchaseCost),
        current_value: sanitizeNum(currentValue),
        quantity: parseInt(quantity) >= 0 ? parseInt(quantity) : 1,
        depreciation_rate: sanitizeNum(depreciationRate, 10),
        location_id: newLocId,
        qr_code: sanitizeStr(qrCode || '', 50),
        qr_public: qrPublic ? true : false,
        linked_asset_ids: Array.isArray(linkedAssetIds) ? linkedAssetIds.map(Number).filter(n => n && n !== assetId) : undefined,
        outbound_tracking: finalOutbound,
        return_tracking: finalReturn,
        return_status: movingAway ? '' : (finalReturn && finalReturn.trim() ? (existing.return_status || 'pending') : undefined),
        pkg_length: pkgLength !== undefined ? sanitizeNum(pkgLength) : undefined,
        pkg_width: pkgWidth !== undefined ? sanitizeNum(pkgWidth) : undefined,
        pkg_height: pkgHeight !== undefined ? sanitizeNum(pkgHeight) : undefined,
        pkg_weight_lbs: pkgWeightLbs !== undefined ? sanitizeNum(pkgWeightLbs) : undefined,
        pkg_weight_oz: pkgWeightOz !== undefined ? sanitizeNum(pkgWeightOz) : undefined
      });

      // Auto-log notes
      const autoNotes = [];
      if (outboundChanged) {
        autoNotes.push(`📦 SHIPPED OUT: Tracking ${sanitizeStr(outboundTracking, 100)} via ${/^1Z/i.test(outboundTracking)?'UPS':/^\d{12,15}$/.test(outboundTracking)?'FedEx':'carrier'} by ${userName}`);
      }
      if (returnTracking && returnTracking.trim() && (!existing.return_tracking || existing.return_tracking !== returnTracking.trim())) {
        autoNotes.push(`📦 RETURN LABEL: Tracking ${sanitizeStr(returnTracking, 100)} added by ${userName}`);
      }
      if (locationChanged) {
        autoNotes.push(`📍 MOVED: ${getLocName(parseInt(existing.location_id))} → ${getLocName(newLocId)} by ${userName}`);
      }
      if (movingAway && (existing.outbound_tracking || existing.return_tracking)) {
        autoNotes.push(`✅ CHECKED IN: Tracking cleared (was outbound: ${existing.outbound_tracking || 'none'}, return: ${existing.return_tracking || 'none'}) by ${userName}`);
      }

      const addedNoteIds = [];
      for (const noteText of autoNotes) {
        const n = db.addNote(assetId, noteText, userName);
        if (n) addedNoteIds.push(n.id);
      }

      // Move linked assets to same location
      const movedLinked = [];
      if (locationChanged && Array.isArray(linkedAssetIds) && linkedAssetIds.length > 0) {
        for (const lid of linkedAssetIds) {
          const linkedId = parseInt(lid);
          if (linkedId && linkedId !== assetId) {
            db.updateAsset(linkedId, { location_id: newLocId });
            movedLinked.push(linkedId);
          }
        }
      }

      res.json({ message: 'Updated', movedLinked, locationId: newLocId, clearedTracking: movingAway });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.delete('/assets/:id', auth, canEdit, (req, res) => {
    try {
      const asset = db.getAsset(parseInt(req.params.id));
      const companyId = getCompanyId(req);
      db.deleteAsset(parseInt(req.params.id));
      if (companyId && asset) db.addAuditLog(companyId, 'deleted', 'asset', asset.name, req.user.displayName || req.user.username);
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.post('/assets/bulk-transfer', auth, canEdit, (req, res) => {
    try {
      const { assetIds, locationId } = req.body;
      const loc = db.getLocation(parseInt(locationId));
      assetIds.forEach(id => {
        const asset = db.getAsset(id);
        const oldLoc = asset?.location_id ? db.getLocation(asset.location_id) : null;
        db.updateAsset(id, { location_id: parseInt(locationId) });
        db.addNote(id, `Transferred from ${oldLoc?.name || 'Unknown'} to ${loc?.name}`, req.user.displayName || req.user.username);
      });
      res.json({ message: `${assetIds.length} assets transferred` });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.post('/assets/bulk-category', auth, canEdit, (req, res) => {
    try {
      const { assetIds, category } = req.body;
      assetIds.forEach(id => {
        const asset = db.getAsset(id);
        const oldCategory = asset?.category || 'Unknown';
        db.updateAsset(id, { category });
        db.addNote(id, `Category changed from "${oldCategory}" to "${category}"`, req.user.displayName || req.user.username);
      });
      res.json({ message: `${assetIds.length} assets updated` });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.post('/assets/bulk-delete', auth, canEdit, (req, res) => {
    try {
      const { assetIds } = req.body;
      const companyId = getCompanyId(req);
      const who = req.user.displayName || req.user.username;
      assetIds.forEach(id => {
        const asset = db.getAsset(id);
        db.deleteAsset(id);
        if (companyId && asset) db.addAuditLog(companyId, 'deleted', 'asset', asset.name, who);
      });
      res.json({ message: `${assetIds.length} assets deleted` });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== PHOTOS ==========
  // Serve thumbnail as binary image (browser-cacheable)
  // Accepts auth via query param since <img> tags can't send headers
  router.get('/photos/:id/thumb', (req, res) => {
    try {
      const token = req.query.token || (req.headers.authorization && req.headers.authorization.replace('Bearer ', ''));
      if (!token) return res.status(401).send('Unauthorized');
      try { jwt.verify(token, JWT_SECRET); } catch(e) { return res.status(401).send('Unauthorized'); }
      const photo = db.getPhotoDataById(parseInt(req.params.id));
      if (!photo || !photo.url) return res.status(404).send('Not found');
      const match = photo.url.match(/^data:([^;]+);base64,(.+)$/);
      if (!match) return res.status(400).send('Invalid photo format');
      const contentType = match[1];
      const buffer = Buffer.from(match[2], 'base64');
      res.set({
        'Content-Type': contentType,
        'Cache-Control': 'public, max-age=31536000, immutable',
        'Content-Length': buffer.length
      });
      res.send(buffer);
    } catch (e) {
      res.status(500).send('Error');
    }
  });

  // Single asset fetch (for optimistic update refresh)
  router.get('/assets/:id', auth, (req, res) => {
    try {
      const asset = db.getAsset(parseInt(req.params.id));
      if (!asset) return res.status(404).json({ error: 'Asset not found' });
      res.json(asset);
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // Get full photos for an asset
  router.get('/assets/:id/photos', auth, (req, res) => {
    try {
      const photos = db.getPhotos(parseInt(req.params.id));
      res.json(photos);
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.post('/assets/:id/photos', auth, canEdit, (req, res) => {
    try {
      const photo = db.addPhoto(parseInt(req.params.id), req.body.url, req.body.name);
      res.json(photo);
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.delete('/assets/:assetId/photos/:photoId', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      const asset = db.getAsset(parseInt(req.params.assetId));
      db.deletePhoto(parseInt(req.params.photoId));
      if (companyId) db.addAuditLog(companyId, 'deleted', 'photo', `Photo from "${asset?.name || 'Unknown'}"`, req.user.displayName || req.user.username);
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== NOTES ==========
  router.post('/assets/:id/notes', auth, (req, res) => {
    try {
      const text = sanitizeStr(req.body.text, 2000);
      if (!text) return res.status(400).json({ error: 'Note text required' });
      const note = db.addNote(parseInt(req.params.id), text, req.user.displayName || req.user.username);
      res.json(note);
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.delete('/assets/:assetId/notes/:noteId', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      const asset = db.getAsset(parseInt(req.params.assetId));
      db.deleteNote(parseInt(req.params.noteId));
      if (companyId) db.addAuditLog(companyId, 'deleted', 'note', `Note from "${asset?.name || 'Unknown'}"`, req.user.displayName || req.user.username);
      res.json({ message: 'Deleted' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== AUDIT LOG ==========
  router.get('/audit-log', auth, isAdmin, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json([]);
    res.json(db.getAuditLog(companyId));
  });

  // ========== FULL PLATFORM EXPORT (Super Admin only) ==========
  router.get('/export-platform', auth, isSuperAdmin, (req, res) => {
    try {
      const data = db.exportFullPlatform();
      res.json(data);
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== PHOTO RESTORE (Super Admin) ==========
  const restoreCompaniesDir = path.join(__dirname, '..', 'database', 'companies');
  
  router.get('/photo-restore/status', auth, isSuperAdmin, (req, res) => {
    try {
      const fs = require('fs');
      const backupFiles = [];
      if (fs.existsSync(restoreCompaniesDir)) {
        fs.readdirSync(restoreCompaniesDir).forEach(f => {
          if (f.endsWith('-photos-backup.json')) {
            const stat = fs.statSync(path.join(restoreCompaniesDir, f));
            const companySlug = f.replace('-photos-backup.json', '');
            backupFiles.push({ file: f, slug: companySlug, size: stat.size });
          }
        });
      }
      res.json({ backups: backupFiles });
    } catch(e) { res.status(500).json({ error: e.message }); }
  });

  router.get('/photo-restore/count/:slug', auth, isSuperAdmin, (req, res) => {
    try {
      const fs = require('fs');
      const { slug } = req.params;
      const splitDir = path.join(restoreCompaniesDir, `${slug}-photos-split`);
      
      // Check if already split
      if (fs.existsSync(splitDir)) {
        const files = fs.readdirSync(splitDir).filter(f => f.endsWith('.json'));
        return res.json({ total: files.length, slug, split: true });
      }
      
      // Check if backup exists
      const backupPath = path.join(restoreCompaniesDir, `${slug}-photos-backup.json`);
      if (!fs.existsSync(backupPath)) return res.status(404).json({ error: 'Backup not found' });
      
      return res.json({ total: 0, slug, split: false, needsSplit: true });
    } catch(e) { res.status(500).json({ error: e.message }); }
  });

  router.post('/photo-restore/split/:slug', auth, isSuperAdmin, (req, res) => {
    try {
      const fs = require('fs');
      const { slug } = req.params;
      const backupPath = path.join(restoreCompaniesDir, `${slug}-photos-backup.json`);
      if (!fs.existsSync(backupPath)) return res.status(404).json({ error: 'Backup not found' });
      
      // This will use a lot of memory but only happens once
      const photos = JSON.parse(fs.readFileSync(backupPath, 'utf8'));
      const splitDir = path.join(restoreCompaniesDir, `${slug}-photos-split`);
      if (!fs.existsSync(splitDir)) fs.mkdirSync(splitDir, { recursive: true });
      
      for (let i = 0; i < photos.length; i++) {
        fs.writeFileSync(path.join(splitDir, `${i}.json`), JSON.stringify(photos[i]));
      }
      
      const count = photos.length;
      photos.length = 0;
      res.json({ split: true, total: count });
    } catch(e) { res.status(500).json({ error: e.message }); }
  });

  router.post('/photo-restore/restore-one/:slug/:index', auth, isSuperAdmin, (req, res) => {
    try {
      const fs = require('fs');
      const { slug, index } = req.params;
      const idx = parseInt(index);
      const photoPath = path.join(restoreCompaniesDir, `${slug}-photos-split`, `${idx}.json`);
      
      if (!fs.existsSync(photoPath)) return res.json({ done: true });
      
      const photo = JSON.parse(fs.readFileSync(photoPath, 'utf8'));
      
      if (!photo || !photo.asset_id || !photo.url) {
        return res.json({ skipped: true, index: idx, reason: 'Invalid photo data' });
      }
      
      const asset = db.getAsset(photo.asset_id);
      if (!asset) {
        return res.json({ skipped: true, index: idx, reason: `Asset #${photo.asset_id} not found` });
      }
      
      db.addPhoto(photo.asset_id, photo.url, photo.name || 'restored');
      res.json({ restored: true, index: idx, assetId: photo.asset_id });
    } catch(e) { 
      res.status(500).json({ error: e.message }); 
    }
  });

  // ========== IMPORT LEGACY DATABASE (Super Admin only) ==========
  // ========== LOAN REQUESTS ==========
  router.post('/assets/:id/loan-request', auth, canEdit, (req, res) => {
    try {
      const assetId = parseInt(req.params.id);
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      const asset = db.getAsset(assetId);
      if (!asset) return res.status(404).json({ error: 'Asset not found' });
      const userName = req.user.displayName || req.user.username;
      const loanReq = db.createLoanRequest(assetId, companyId, userName);
      // Store includePackage flag on the loan request
      if (req.body && req.body.includePackage) {
        db.updateLoanRequest(loanReq.token, { include_package: true });
      }
      db.addNote(assetId, `📋 LOAN REQUEST: Link created by ${userName} — awaiting shipping info`, userName);
      res.json(loanReq);
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.delete('/assets/:id/loan-requests', auth, canEdit, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      db.clearLoanRequests(parseInt(req.params.id), companyId);
      const userName = req.user.displayName || req.user.username;
      db.addNote(parseInt(req.params.id), `🔄 LOAN CLEARED: Shipping info reset by ${userName}`, userName);
      res.json({ message: 'Loan requests cleared' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  router.get('/assets/:id/loan-requests', auth, (req, res) => {
    const companyId = getCompanyId(req);
    if (!companyId) return res.json([]);
    res.json(db.getLoanRequestsForAsset(parseInt(req.params.id), companyId));
  });

  // Public loan request form — no auth
  router.get('/public/loan-request/:token', (req, res) => {
    const loanReq = db.getLoanRequest(req.params.token);
    if (!loanReq) return res.status(404).json({ error: 'Request not found or expired' });
    const asset = db.getAsset(loanReq.asset_id);
    res.json({ token: loanReq.token, status: loanReq.status, assetName: asset?.name || 'Equipment', shipTo: loanReq.ship_to });
  });

  router.post('/public/loan-request/:token', (req, res) => {
    try {
      const loanReq = db.getLoanRequest(req.params.token);
      if (!loanReq) return res.status(404).json({ error: 'Request not found' });
      const { name, email, phone, company, address, address2, city, state, zipcode, country, pkg_length, pkg_width, pkg_height, pkg_weight_lbs, pkg_weight_oz } = req.body;
      if (!name || !address || !city || !state || !zipcode) return res.status(400).json({ error: 'Name, address, city, state, and ZIP are required' });
      const shipTo = { name: sanitizeStr(name, 200), email: sanitizeStr(email || '', 200), phone: sanitizeStr(phone || '', 30), company: sanitizeStr(company || '', 200), address: sanitizeStr(address, 300), address2: sanitizeStr(address2 || '', 200), city: sanitizeStr(city, 100), state: sanitizeStr(state, 50), zipcode: sanitizeStr(zipcode, 20), country: sanitizeStr(country || 'United States', 100) };
      db.updateLoanRequest(req.params.token, { ship_to: shipTo, status: 'ready', filled_at: new Date().toISOString() });
      // Save package dimensions to the asset if provided
      if (pkg_length || pkg_width || pkg_height || pkg_weight_lbs) {
        const pkgUpdates = {};
        if (pkg_length) pkgUpdates.pkg_length = sanitizeStr(pkg_length, 10);
        if (pkg_width) pkgUpdates.pkg_width = sanitizeStr(pkg_width, 10);
        if (pkg_height) pkgUpdates.pkg_height = sanitizeStr(pkg_height, 10);
        if (pkg_weight_lbs) pkgUpdates.pkg_weight_lbs = sanitizeStr(pkg_weight_lbs, 10);
        if (pkg_weight_oz) pkgUpdates.pkg_weight_oz = sanitizeStr(pkg_weight_oz, 10);
        db.updateAsset(loanReq.asset_id, pkgUpdates);
      }
      db.addNote(loanReq.asset_id, `✅ LOAN INFO RECEIVED: ${shipTo.name}${shipTo.company ? ' ('+shipTo.company+')' : ''}, ${shipTo.city}, ${shipTo.state} ${shipTo.zipcode}`, 'System');
      res.json({ message: 'Shipping information saved!' });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // ========== QR CODES ==========
  // Generate unique QR codes (returns array of unique IDs)
  router.post('/qr/generate', auth, isAdmin, (req, res) => {
    try {
      const count = Math.min(parseInt(req.body.count) || 1, 100);
      const companyId = getCompanyId(req);
      if (!companyId) return res.status(400).json({ error: 'Company context required' });
      const codes = db.generateQrCodes(companyId, count);
      res.json({ codes });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // Get all generated QR codes for the company
  router.get('/qr/codes', auth, (req, res) => {
    try {
      const companyId = getCompanyId(req);
      if (!companyId) return res.json([]);
      res.json(db.getQrCodes(companyId));
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // Verify QR PIN
  router.post('/public/verify-pin', (req, res) => {
    try {
      const { qrCode, pin } = req.body;
      if (!qrCode || !pin) return res.status(400).json({ error: 'QR code and PIN required' });
      const asset = db.getAssetByQrCode(qrCode);
      if (!asset) return res.status(404).json({ error: 'Asset not found' });
      // If asset is marked public by admin, no PIN needed
      if (asset.qr_public) return res.json({ verified: true });
      // Verify against any user's PIN in that company
      const companyUsers = db.getUsers(asset.company_id);
      const valid = companyUsers.some(u => u.qr_pin === pin);
      if (!valid) return res.status(401).json({ error: 'Invalid PIN' });
      res.json({ verified: true });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // Check if a QR code requires PIN
  router.get('/public/pin-required/:qrCode', (req, res) => {
    try {
      const asset = db.getAssetByQrCode(req.params.qrCode);
      if (!asset) return res.status(404).json({ error: 'Asset not found' });
      // PIN required unless admin has explicitly made this asset public
      res.json({ pinRequired: !asset.qr_public });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // Public asset view by QR code (NO auth required — this is what the QR code links to)
  router.get('/public/asset/:qrCode', (req, res) => {
    try {
      const asset = db.getAssetByQrCode(req.params.qrCode);
      if (!asset) return res.status(404).json({ error: 'Asset not found' });
      // Return limited public info (no internal notes, no values)
      res.json({
        name: asset.name,
        category: asset.category,
        serialNumber: asset.serial_number,
        partNumber: asset.part_number,
        description: asset.description,
        quantity: asset.quantity,
        locationName: asset.location_name,
        qrCode: asset.qr_code,
        photos: (asset.photos || []).map(p => ({ id: p.id, name: p.name })),
        thumbnailPhotoId: asset.thumbnailPhotoId
      });
    } catch (e) {
      res.status(500).json({ error: e.message });
    }
  });

  // Public photo access (for QR code scanned assets)
  router.get('/public/photo/:id', (req, res) => {
    try {
      const photo = db.getPhotoDataById(parseInt(req.params.id));
      if (!photo || !photo.url) return res.status(404).send('Not found');
      const match = photo.url.match(/^data:([^;]+);base64,(.+)$/);
      if (!match) return res.status(400).send('Invalid');
      const buffer = Buffer.from(match[2], 'base64');
      res.set({ 'Content-Type': match[1], 'Cache-Control': 'public, max-age=86400' });
      res.send(buffer);
    } catch (e) {
      res.status(500).send('Error');
    }
  });

  router.post('/import-legacy', auth, isSuperAdmin, (req, res) => {
    try {
      const { legacyData, companyName, masterAdmin } = req.body;

      if (!legacyData) {
        return res.status(400).json({ error: 'legacyData is required (the old Kassets v1 database JSON)' });
      }
      if (!companyName) {
        return res.status(400).json({ error: 'companyName is required (name for the new company)' });
      }

      const result = db.importLegacyData(legacyData, companyName, masterAdmin || null);

      console.log(`\n🔄 LEGACY IMPORT COMPLETE:`);
      console.log(`   Company: ${result.companyName} (ID: ${result.companyId})`);
      console.log(`   Assets: ${result.imported.assets}, Locations: ${result.imported.locations}`);
      console.log(`   Categories: ${result.imported.categories}, Photos: ${result.imported.photos}, Notes: ${result.imported.notes}`);
      console.log(`   Users: ${result.imported.users.length}\n`);

      res.json({
        message: 'Legacy data imported successfully',
        ...result
      });
    } catch (e) {
      console.error('Import error:', e.message);
      res.status(400).json({ error: e.message });
    }
  });

  // Global error handler
  router.use((err, req, res, next) => {
    console.error('❌ Unhandled route error:', err.message);
    res.status(500).json({ error: 'Internal server error' });
  });

  return router;
};
