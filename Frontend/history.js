let currentConversationId = null;

if (!isLoggedIn()) window.location.href = 'login.html';

// Populate sidebar account panel
(function() {
  const nameEl  = document.getElementById('sidebar-user-name');
  const emailEl = document.getElementById('sidebar-user-email');
  const avatarEl= document.getElementById('sidebar-avatar');
  const n = (typeof getUserName  === 'function') ? getUserName()  : (localStorage.getItem('user_name')  || '');
  const e = (typeof getUserEmail === 'function') ? getUserEmail() : (localStorage.getItem('user_email') || '');
  if (nameEl)   nameEl.textContent  = n;
  if (emailEl)  emailEl.textContent = e;
  if (avatarEl) avatarEl.textContent = n ? n.charAt(0).toUpperCase() : '?';
})();

function toggleSidebar() {
  if (window.innerWidth > 900) return;
  const sidebar = document.getElementById('sidebar');
  const overlay = document.getElementById('sidebar-overlay');
  if (!sidebar) return;
  const isOpen  = sidebar.style.left === '0px';
  sidebar.style.left    = isOpen ? '-320px' : '0px';
  if (overlay) overlay.style.display = isOpen ? 'none' : 'block';
  if (!isOpen) loadHistoryList();
}

async function loadHistoryList() {
  const list = document.getElementById('history-list');
  list.replaceChildren(makeHistoryMessage('Loading...'));
  try {
    const conversations = await loadConversations();
    if (conversations.length === 0) {
      list.replaceChildren(makeHistoryMessage('No saved conversations yet.'));
      return;
    }
    const items = conversations.map(c => {
      const item = document.createElement('div');
      item.className = 'history-item';
      item.addEventListener('click', () => openConversation(c.id));

      const title = document.createElement('div');
      title.className = 'history-item-title';
      title.textContent = c.title || 'Untitled conversation';
      item.appendChild(title);

      const meta = document.createElement('div');
      meta.className = 'history-item-meta';
      const topic = document.createElement('span');
      topic.textContent = c.topic ? `● ${c.topic}` : 'General';
      const date = document.createElement('span');
      date.textContent = formatDate(c.updated_at);
      meta.append(topic, date);
      item.appendChild(meta);

      const remove = document.createElement('button');
      remove.className = 'history-item-delete';
      remove.type = 'button';
      remove.textContent = '✕';
      remove.setAttribute('aria-label', 'Delete conversation');
      remove.addEventListener('click', event => {
        event.stopPropagation();
        confirmDelete(c.id);
      });
      item.appendChild(remove);
      return item;
    });
    list.replaceChildren(...items);
  } catch(e) {
    const error = makeHistoryMessage('Failed to load history.');
    error.style.color = '#f87171';
    list.replaceChildren(error);
  }
}

function makeHistoryMessage(message) {
  const paragraph = document.createElement('p');
  paragraph.style.cssText = 'font-size:12px;color:var(--muted);padding:12px;';
  paragraph.textContent = message;
  return paragraph;
}

async function openConversation(id) {
  try {
    const convo = await loadConversation(id);
    currentConversationId = convo.id;
    document.getElementById('messages').innerHTML = '';
    history = [];

    if (convo.topic && TOPICS[convo.topic]) {
      activeTopic = convo.topic;
      document.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
      document.getElementById('topic-indicator').style.display = 'flex';
      document.getElementById('topic-label').textContent = `Focused on: ${TOPICS[convo.topic].label}`;
    }

    convo.messages.forEach(m => addMessage(m.role === 'user' ? 'user' : 'bot', m.content));
    history = convo.messages.map(m => ({ role: m.role, content: m.content }));
    toggleSidebar();
  } catch(e) {
    console.error('Failed to load conversation:', e);
  }
}

function newChat() {
  currentConversationId = null;
  history = [];
  activeTopic = null;
  document.getElementById('messages').innerHTML = '';
  document.getElementById('topic-indicator').style.display = 'none';
  document.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
  addMessage('bot', 'New chat started. How can I help you today?');
  toggleSidebar();
}

async function autoSave() {
  if (history.length < 2) return;
  const firstUser = history.find(m => m.role === 'user');
  const title = firstUser
    ? firstUser.content.substring(0, 52) + (firstUser.content.length > 52 ? '…' : '')
    : 'New conversation';
  try {
    currentConversationId = await saveConversation(currentConversationId, title, activeTopic, history);
  } catch(e) {
    console.error('Auto-save failed:', e);
  }
}

async function confirmDelete(id) {
  if (!confirm('Delete this conversation?')) return;
  await deleteConversation(id);
  loadHistoryList();
}

function formatDate(isoString) {
  const date = new Date(isoString);
  const diff = Date.now() - date;
  if (diff < 60000)        return 'Just now';
  if (diff < 3600000)      return Math.floor(diff/60000) + 'm ago';
  if (diff < 86400000)     return Math.floor(diff/3600000) + 'h ago';
  if (diff < 604800000)    return Math.floor(diff/86400000) + 'd ago';
  return date.toLocaleDateString();
}
