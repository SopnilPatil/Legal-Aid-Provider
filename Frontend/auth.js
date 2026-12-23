const LOCAL_API = 'http://127.0.0.1:8000/api';
const FILE_API = localStorage.getItem('api_base_url') || LOCAL_API;
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]']);
const isBackendHosted = window.location.pathname.startsWith('/site/');
const isLoopbackDevServer =
  LOCAL_HOSTS.has(window.location.hostname) &&
  !isBackendHosted;
const API = window.API_BASE_URL ||
  (window.location.protocol === 'file:' || isLoopbackDevServer
    ? (window.location.protocol === 'file:' ? FILE_API : LOCAL_API)
    : '/api');
window.API_BASE_URL = API;

function saveAuth(token, name, email) {
  localStorage.setItem('token',      token);
  localStorage.setItem('user_name',  name);
  localStorage.setItem('user_email', email);
}

function getToken()    { return localStorage.getItem('token'); }
function getUserName() { return localStorage.getItem('user_name') || 'User'; }

function getUserEmail() { return localStorage.getItem('user_email') || ''; }

function isLoggedIn() {
  const token = getToken();
  if (!token) return false;
  try {
    const payload = JSON.parse(atob(token.split('.')[1]));
    if (payload.exp && Date.now() >= payload.exp * 1000) {
      localStorage.removeItem('token');
      localStorage.removeItem('user_name');
      localStorage.removeItem('user_email');
      return false;
    }
    return true;
  } catch (e) {
    return false;
  }
}

function logout() {
  localStorage.removeItem('token');
  localStorage.removeItem('user_name');
  localStorage.removeItem('user_email');
  window.location.href = 'login.html';
}

async function requestSignupOtp(name, email, password) {
  let res;
  try {
    res = await fetch(`${API}/auth/signup/request-otp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, email, password })
    });
  } catch (err) {
    throw new Error('Cannot connect to backend server. Make sure the backend is running at ' + API);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || 'Could not send verification code');
  return data;
}

async function resendSignupOtp(email) {
  let res;
  try {
    res = await fetch(`${API}/auth/signup/resend-otp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email })
    });
  } catch (err) {
    throw new Error('Cannot connect to backend server. Make sure the backend is running at ' + API);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || 'Could not resend verification code');
  return data;
}

async function verifySignupOtp(email, otp) {
  let res;
  try {
    res = await fetch(`${API}/auth/signup/verify-otp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, otp })
    });
  } catch (err) {
    throw new Error('Cannot connect to backend server. Make sure the backend is running at ' + API);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || 'Verification failed');
  saveAuth(data.token, data.name, data.email);
  return data;
}

async function signup(name, email, password) {
  return requestSignupOtp(name, email, password);
}

async function login(email, password) {
  let res;
  try {
    res = await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password })
    });
  } catch (err) {
    throw new Error('Cannot connect to backend server. Make sure the backend is running at ' + API);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error((data.detail || 'Login failed') + ' (HTTP ' + res.status + '; ' + res.url + ')');
  }
  saveAuth(data.token, data.name, data.email);
}

async function saveConversation(conversationId, title, topic, messages) {
  const token = getToken();
  if (!token) return null;
  const res = await fetch(`${API}/history/save`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`
    },
    body: JSON.stringify({ conversation_id: conversationId, title, topic, messages })
  });
  if (res.status === 401) {
    logout();
    throw new Error('Session expired');
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || 'Failed to save conversation');
  }
  const data = await res.json();
  return data.id;
}

async function loadConversations() {
  const token = getToken();
  if (!token) return [];
  const res = await fetch(`${API}/history`, {
    headers: { 'Authorization': `Bearer ${token}` }
  });
  if (res.status === 401) {
    logout();
    return [];
  }
  if (!res.ok) throw new Error('Failed to load conversations');
  return await res.json();
}

async function loadConversation(id) {
  const token = getToken();
  if (!token) throw new Error('Not authenticated');
  const res = await fetch(`${API}/history/${id}`, {
    headers: { 'Authorization': `Bearer ${token}` }
  });
  if (res.status === 401) {
    logout();
    throw new Error('Session expired');
  }
  if (!res.ok) throw new Error('Failed to load conversation');
  return await res.json();
}

async function deleteConversation(id) {
  const token = getToken();
  if (!token) return;
  const res = await fetch(`${API}/history/${id}`, {
    method: 'DELETE',
    headers: { 'Authorization': `Bearer ${token}` }
  });
  if (res.status === 401) {
    logout();
    throw new Error('Session expired');
  }
}

async function deleteMyAccount() {
  if (!confirm(
    'Permanently delete your account, saved conversations, and case records from the active database? Copies in administrator backups may remain.'
  )) return;

  let password = prompt('Enter your current password to confirm account deletion.');
  if (password === null || !password) return;
  try {
    const response = await fetch(`${API}/auth/account`, {
      method: 'DELETE',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${getToken()}`
      },
      body: JSON.stringify({ password })
    });
    password = '';
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'Unable to delete account');

    localStorage.removeItem('token');
    localStorage.removeItem('user_name');
    localStorage.removeItem('user_email');
    alert('Your account and its active conversations and case records were deleted.');
    window.location.replace('login.html');
  } catch (error) {
    password = '';
    alert(error.message || 'Unable to delete account. Please try again.');
  }
}
