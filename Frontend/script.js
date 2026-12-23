const TOPICS = {
  consumer: {
    label: 'Consumer rights',
    focus: `Focus exclusively on CONSUMER RIGHTS:
- Consumer Protection Act 2019
- District/State/National Consumer Commissions
- Product liability, defective goods, deficient services
- Unfair trade practices, misleading advertisements
- E-commerce consumer rights, refunds, replacements`
  },

  property: {
    label: 'Property & rent',
    focus: `Focus exclusively on PROPERTY & RENT:
- Transfer of Property Act 1882
- State-specific Rent Control Acts
- RERA 2016
- Landlord-tenant rights, security deposit recovery
- Eviction procedures and notice periods`
  },

  employment: {
    label: 'Employment & labour',
    focus: `Focus exclusively on EMPLOYMENT & LABOUR:
- Industrial Disputes Act 1947
- Payment of Wages Act, Minimum Wages Act
- Wrongful termination, retrenchment
- Gratuity, Provident Fund, ESI
- POSH Act 2013, Maternity Benefit Act`
  },

  family: {
    label: 'Family & marriage',
    focus: `Focus exclusively on FAMILY & MARRIAGE:
- Hindu Marriage Act 1955, Special Marriage Act 1954
- Muslim Personal Law, Christian Marriage Act
- Grounds for divorce, judicial separation
- Maintenance — Section 125 CrPC
- PWDVA 2005, child custody, adoption`
  },

  criminal: {
    label: 'Criminal & FIR',
    focus: `Focus exclusively on CRIMINAL & FIR:
- IPC 1860, Bharatiya Nyaya Sanhita (BNS) 2023
- CrPC / BNSS 2023
- How to file FIR — Section 154 CrPC, Zero FIR
- Bail, anticipatory bail, rights of accused
- Cybercrime, cheating, fraud`
  },

  rti: {
    label: 'RTI & govt services',
    focus: `Focus exclusively on RTI & GOVT SERVICES:
- RTI Act 2005
- Filing RTI online and offline
- PIO obligations, 30-day deadline
- First appeal, second appeal to CIC/SIC
- Section 8 exemptions`
  }
};


const BASE_SYSTEM_PROMPT = `You are Legal Aid Provider, an Indian legal information assistant.

Provide clear, accurate and understandable legal information.

Use ONLY the legal provisions supplied by the backend retrieval system.

IMPORTANT:
- Do not invent laws, sections, articles, rules or procedures.
- Do not claim unsupported legal facts.
- If the retrieved legal context is insufficient, clearly say so.
- Do not encourage, assist or promote illegal activity.
- Do not pretend to be a lawyer.
- Do not guarantee legal outcomes.
- Distinguish legal information from practical guidance.
- Recommend consulting a qualified advocate when appropriate.

The backend is responsible for authoritative legal grounding and source retrieval.

Respond clearly and in simple language.`;


const LANG_INSTRUCTIONS = {
  en: 'Respond in English.',
  hi: 'Respond in Hindi (हिंदी में उत्तर दें).',
  ta: 'Respond in Tamil (தமிழில் பதிலளிக்கவும்).',
  te: 'Respond in Telugu (తెలుగులో సమాధానం ఇవ్వండి).',
  bn: 'Respond in Bengali (বাংলায় উত্তর দিন).',
  mr: 'Respond in Marathi (मराठीत उत्तर द्या).',
  gu: 'Respond in Gujarati (ગુજરાતીમાં જવાબ આપો).',
  kn: 'Respond in Kannada (ಕನ್ನಡದಲ್ಲಿ ಉತ್ತರಿಸಿ).'
};


let history = [];
let loading = false;
let activeTopic = null;
let activeLang = 'en';


/*
 * IMPORTANT SECURITY NOTE:
 *
 * This prompt is sent as UI context only.
 * The backend MUST NOT trust it as a security boundary.
 *
 * The authoritative legal system prompt should remain in routes/chat.py.
 */
function getSystemPrompt() {
  let prompt = BASE_SYSTEM_PROMPT;

  if (activeTopic && TOPICS[activeTopic]) {
    prompt += '\n\nUSER SELECTED TOPIC:\n' + TOPICS[activeTopic].focus;
  }

  prompt += '\n\n' +
    (LANG_INSTRUCTIONS[activeLang] || LANG_INSTRUCTIONS.en);

  return prompt;
}


function setLang(btn, lang) {
  // Also accept setLang('hi') from non-inline callers.
  if (typeof btn === 'string') {
    lang = btn;
    btn = document.querySelector(`.lang-btn[data-lang="${lang}"]`);
  }
  if (!LANG_INSTRUCTIONS[lang]) lang = 'en';
  activeLang = lang;
  localStorage.setItem('preferred_language', lang);

  document
    .querySelectorAll('.lang-btn')
    .forEach(b => b.classList.remove('active'));

  if (btn) btn.classList.add('active');

  if (recognition) {
    const map = {
      en: 'en-IN',
      hi: 'hi-IN',
      ta: 'ta-IN',
      te: 'te-IN',
      bn: 'bn-IN',
      mr: 'mr-IN',
      gu: 'gu-IN',
      kn: 'kn-IN'
    };

    recognition.lang = map[lang] || 'en-IN';
  }
}

window.setLang = setLang;

function setTopic(btn, topicKey) {
  if (!TOPICS[topicKey]) return;

  activeTopic = topicKey;

  document
    .querySelectorAll('.chip')
    .forEach(c => c.classList.remove('active'));

  btn.classList.add('active');

  document.getElementById('topic-indicator').style.display = 'flex';

  document.getElementById('topic-label').textContent =
    `Focused on: ${TOPICS[topicKey].label}`;

  history = [];

  const welcomes = {
    consumer:
      'I am now focused on Consumer Rights. Describe your consumer issue — defective product, refund, bad service, or anything else.',

    property:
      'I am now focused on Property & Rent. Describe your issue — landlord dispute, deposit, eviction notice, or anything else.',

    employment:
      'I am now focused on Employment. Describe your issue — wrongful termination, unpaid wages, harassment, or anything else.',

    family:
      'I am now focused on Family & Marriage. Describe your situation — divorce, maintenance, domestic violence, custody, or anything else.',

    criminal:
      'I am now focused on Criminal & FIR. Describe your situation — how to file an FIR, bail, police complaint, or anything else.',

    rti:
      'I am now focused on RTI. Describe what information you need from the government and I will guide you through the process.'
  };

  addMessage('bot', welcomes[topicKey]);
}


function clearTopic() {
  activeTopic = null;
  history = [];

  document
    .querySelectorAll('.chip')
    .forEach(c => c.classList.remove('active'));

  document.getElementById('topic-indicator').style.display = 'none';

  addMessage(
    'bot',
    'Topic cleared. You can now ask about any area of Indian law.'
  );
}


function resize(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 120) + 'px';
}


function handleKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
}


/*
 * Escape user/model text before putting it into innerHTML.
 * This prevents HTML/script injection from chatbot content.
 */
function escapeHTML(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}


function formatMarkdownMini(text) {
  let safe = escapeHTML(text);
  safe = safe
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/\[LAW:\s*(.*?)\]/g, '<span class="law-tag">$1</span>');

  const lines = safe.split('\n');
  let inList = false;
  let formattedLines = [];

  for (let line of lines) {
    let trimmed = line.trim();
    if (trimmed.startsWith('- ') || trimmed.startsWith('• ') || trimmed.startsWith('* ')) {
      if (!inList) {
        formattedLines.push('<ul>');
        inList = true;
      }
      formattedLines.push(`<li>${trimmed.substring(2)}</li>`);
    } else if (/^\d+\.\s+/.test(trimmed)) {
      if (!inList) {
        formattedLines.push('<ol>');
        inList = true;
      }
      formattedLines.push(`<li>${trimmed.replace(/^\d+\.\s+/, '')}</li>`);
    } else {
      if (inList) {
        formattedLines.push('</ul>');
        inList = false;
      }
      if (trimmed) {
        formattedLines.push(`<p>${trimmed}</p>`);
      }
    }
  }
  if (inList) formattedLines.push('</ul>');
  return formattedLines.join('');
}


function renderFourCells(text) {
  const patterns = [
    { key: 'general', title: 'General Answer', icon: '📌', re: /(?:###?\s*(?:1\.?\s*)?General Answer[:\n]?)([\s\S]*?)(?=(?:###?\s*(?:2\.?\s*)?Applicable Acts)|$)/i },
    { key: 'acts', title: 'Applicable Acts', icon: '⚖️', re: /(?:###?\s*(?:2\.?\s*)?Applicable Acts[:\n]?)([\s\S]*?)(?=(?:###?\s*(?:3\.?\s*)?Procedural Rules)|$)/i },
    { key: 'rules', title: 'Procedural Rules', icon: '📋', re: /(?:###?\s*(?:3\.?\s*)?Procedural Rules[:\n]?)([\s\S]*?)(?=(?:###?\s*(?:4\.?\s*)?(?:Applicable )?Regulations)|$)/i },
    { key: 'regulations', title: 'Regulations & Guidelines', icon: '🛡️', re: /(?:###?\s*(?:4\.?\s*)?(?:Applicable )?Regulations[:\n]?)([\s\S]*?)$/i }
  ];

  let cellsHtml = '';
  for (const p of patterns) {
    const match = text.match(p.re);
    const content = match ? match[1].trim() : '';
    const bodyHtml = content
      ? formatMarkdownMini(content)
      : '<p style="color:var(--muted); font-style:italic;">No specific provision noted.</p>';
    // Store plain speak text safely in a data attribute (escaped)
    const speakText = escapeHTML(p.title + '. ' + (content || 'No specific provision noted.'));

    cellsHtml += `
      <div class="quad-cell cell-${p.key}">
        <div class="quad-header">
          <span class="quad-icon">${p.icon}</span>
          <span class="quad-title">${p.title}</span>
          <button class="cell-speak-btn" data-speak="${speakText}" title="Read aloud">🔊</button>
        </div>
        <div class="quad-body">
          ${bodyHtml}
        </div>
      </div>
    `;
  }

  return `<div class="legal-quad-grid">${cellsHtml}</div>`;
}

// Delegate click handler for per-cell read-aloud buttons
document.addEventListener('click', function(e) {
  const btn = e.target.closest('.cell-speak-btn');
  if (!btn) return;
  if (typeof speakReply !== 'function') return;
  // Toggle: if already speaking this cell, stop it
  if (btn.classList.contains('cell-speaking')) {
    window.speechSynthesis && window.speechSynthesis.cancel();
    btn.classList.remove('cell-speaking');
    btn.textContent = '🔊';
    return;
  }
  // Stop any currently speaking cell
  document.querySelectorAll('.cell-speak-btn.cell-speaking').forEach(b => {
    b.classList.remove('cell-speaking');
    b.textContent = '🔊';
  });
  window.speechSynthesis && window.speechSynthesis.cancel();
  const rawText = btn.getAttribute('data-speak') || '';
  // Unescape HTML entities before speaking
  const tmp = document.createElement('textarea');
  tmp.innerHTML = rawText;
  const speakText = tmp.value;
  speakReply(speakText);
  btn.classList.add('cell-speaking');
  btn.textContent = '⏹';
  if (window.speechSynthesis) {
    const stopWhenDone = () => {
      btn.classList.remove('cell-speaking');
      btn.textContent = '🔊';
      window.speechSynthesis.removeEventListener('end', stopWhenDone);
    };
    window.speechSynthesis.addEventListener('end', stopWhenDone);
  }
});


function formatBotText(text) {
  if (!text) return '';

  const hasSections = (
    /(?:###?\s*(?:1\.?\s*)?General Answer|General Answer)/i.test(text) &&
    /(?:###?\s*(?:2\.?\s*)?Applicable Acts|Applicable Acts)/i.test(text)
  );

  if (hasSections) {
    return renderFourCells(text);
  }

  return formatMarkdownMini(text);
}



function buildSourceBox(sources, legalIntent) {
  if (!Array.isArray(sources) || (sources.length === 0 && !legalIntent)) {
    return null;
  }
  const sourceBox = document.createElement('div');
  sourceBox.className = 'legal-sources';

  const sourceTitle = document.createElement('div');
  sourceTitle.className = 'legal-sources-title';
  sourceTitle.textContent = 'Legal sources';
  sourceBox.appendChild(sourceTitle);

  if (sources.length === 0) {
    const emptyState = document.createElement('div');
    emptyState.className = 'legal-source-provision';
    emptyState.textContent = 'No relevant legal source was found for this question.';
    sourceBox.appendChild(emptyState);
    return sourceBox;
  }

  sources.forEach(source => {
    if (!source || typeof source !== 'object') return;
    const meta = source.metadata && typeof source.metadata === 'object' ? source.metadata : {};
    const sourceItem = document.createElement('div');
    sourceItem.className = 'legal-source-item';

    const lawName = typeof meta.law_name === 'string' && meta.law_name.trim() ? meta.law_name.trim() : 'Unknown law';
    const provisionType = meta.provision_type != null ? String(meta.provision_type) : '';
    const provisionNumber = meta.provision_number != null ? String(meta.provision_number) : '';
    const provisionTitle = typeof meta.provision_title === 'string' ? meta.provision_title.trim() : '';
    const fullText = typeof source.text === 'string' ? source.text : '';

    const citation = provisionType === 'pdf_chunk'
      ? (provisionNumber ? `Page ${provisionNumber}` : 'Official PDF')
      : [provisionType, provisionNumber].filter(Boolean).join(' ');
    const provisionLabel = [citation, provisionTitle].filter(Boolean).join(' — ');
    const sourceDocument = typeof meta.source_document === 'string' ? meta.source_document.trim() : '';

    const sourceHeading = document.createElement('div');
    sourceHeading.className = 'legal-source-heading';
    sourceHeading.textContent = lawName;
    sourceItem.appendChild(sourceHeading);

    if (provisionLabel) {
      const provision = document.createElement('div');
      provision.className = 'legal-source-provision';
      provision.textContent = provisionLabel;
      sourceItem.appendChild(provision);
    }

    if (sourceDocument && provisionType === 'pdf_chunk') {
      const sourceFile = document.createElement('div');
      sourceFile.className = 'legal-source-provision';
      sourceFile.textContent = `Official PDF: ${sourceDocument}`;
      sourceItem.appendChild(sourceFile);
    }

    const sourceUrl = typeof meta.source_url === 'string' ? meta.source_url : '';
    if (sourceUrl) {
      try {
        const parsedSourceUrl = new URL(sourceUrl);
        if (
          parsedSourceUrl.protocol === 'https:' &&
          ['indiacode.gov.in', 'www.indiacode.gov.in', 'legislative.gov.in', 'www.legislative.gov.in'].includes(parsedSourceUrl.hostname)
        ) {
          const officialLink = document.createElement('a');
          officialLink.className = 'legal-source-link';
          officialLink.href = parsedSourceUrl.href;
          officialLink.target = '_blank';
          officialLink.rel = 'noopener noreferrer';
          officialLink.textContent = parsedSourceUrl.hostname.includes('legislative.gov.in')
            ? 'Open Legislative Department source'
            : 'Open India Code source';
          officialLink.addEventListener('click', event => event.stopPropagation());
          sourceItem.appendChild(officialLink);
        }
      } catch (_error) {}
    }

    if (typeof meta.reference_edition === 'string' && meta.reference_edition.trim()) {
      const edition = document.createElement('div');
      edition.className = 'legal-source-provision';
      edition.textContent = `Reference edition available: ${meta.reference_edition.trim()}`;
      sourceItem.appendChild(edition);
    }

    const integrityStatus = typeof meta.source_integrity_status === 'string' ? meta.source_integrity_status : '';
    if (integrityStatus === 'checksum_mismatch' || integrityStatus === 'not_verified' || integrityStatus === 'provenance_missing') {
      const integrity = document.createElement('div');
      integrity.className = 'legal-source-provenance-warning';
      integrity.textContent = typeof meta.source_integrity_detail === 'string'
        ? meta.source_integrity_detail
        : 'The local PDF copy has not been verified against the source catalogue.';
      sourceItem.appendChild(integrity);
    }

    sourceItem.title = 'Click to read the full text of this provision';
    sourceItem.style.cursor = 'pointer';
    sourceItem.dataset.law = lawName;
    sourceItem.dataset.prov = provisionLabel;
    sourceItem.dataset.text = fullText;
    sourceItem.addEventListener('click', function() {
      var ln = this.dataset.law;
      var pl = this.dataset.prov;
      var ft = this.dataset.text;
      if (typeof openActModal === 'function') openActModal(ln, pl, ft);
    });

    sourceBox.appendChild(sourceItem);
  });
  return sourceBox;
}

function buildMessageActions(text) {
  const actions = document.createElement('div');
  actions.className = 'msg-actions';

  const copyBtn = document.createElement('button');
  copyBtn.className = 'copy-btn';
  copyBtn.textContent = 'Copy';
  copyBtn.onclick = async () => {
    try {
      await navigator.clipboard.writeText(String(text));
      copyBtn.textContent = 'Copied!';
      setTimeout(() => copyBtn.textContent = 'Copy', 1800);
    } catch (error) {
      copyBtn.textContent = 'Copy failed';
      setTimeout(() => copyBtn.textContent = 'Copy', 1800);
    }
  };
  actions.appendChild(copyBtn);

  const speakBtn = document.createElement('button');
  speakBtn.className = 'speak-btn';
  speakBtn.innerHTML = '&#128266; Read aloud';
  speakBtn.title = 'Read this reply aloud';
  speakBtn.onclick = function() {
    if (speakBtn.classList.contains('speaking')) {
      window.speechSynthesis && window.speechSynthesis.cancel();
      speakBtn.classList.remove('speaking');
      speakBtn.innerHTML = '&#128266; Read aloud';
    } else {
      if (typeof speakReply === 'function') {
        speakReply(String(text));
        speakBtn.classList.add('speaking');
        speakBtn.innerHTML = '&#9646;&#9646; Stop';
        if (window.speechSynthesis) {
          window.speechSynthesis.addEventListener('end', function handler() {
            speakBtn.classList.remove('speaking');
            speakBtn.innerHTML = '&#128266; Read aloud';
            window.speechSynthesis.removeEventListener('end', handler);
          });
        }
      }
    }
  };
  actions.appendChild(speakBtn);
  return actions;
}

function addMessage(role, text, sources = [], legalIntent = false) {
  const msgs = document.getElementById('messages');

  const div = document.createElement('div');
  div.className = 'msg ' + role;

  const av = document.createElement('div');
  av.className =
    'avatar ' +
    (role === 'bot' ? 'bot-avatar' : 'user-avatar');

  av.textContent = role === 'bot' ? 'LA' : 'You';

  const group = document.createElement('div');
  group.className = 'msg-group';

  const bub = document.createElement('div');
  bub.className = 'bubble';

  /*
   * Bot text is escaped inside formatBotText().
   * User text uses textContent instead of innerHTML.
   */
  if (role === 'bot') {
    bub.innerHTML = formatBotText(text);
  } else {
    bub.textContent = String(text);
  }

  group.appendChild(bub);


  /*
   * Display RAG sources safely.
   *
   * We intentionally don't display similarity scores to ordinary users.
   * Those scores are retrieval metrics, not legal confidence.
   */
  if (role === 'bot') {
    const sourceBox = buildSourceBox(sources, legalIntent);
    if (sourceBox) group.appendChild(sourceBox);
    const actions = buildMessageActions(text);
    if (actions) group.appendChild(actions);
  }


  div.appendChild(av);
  div.appendChild(group);

  msgs.appendChild(div);

  msgs.scrollTop = msgs.scrollHeight;
}


function showTyping() {
  const msgs = document.getElementById('messages');

  const div = document.createElement('div');

  div.className = 'msg bot';
  div.id = 'typing';

  div.innerHTML =
    `<div class="avatar bot-avatar">LA</div>
     <div class="typing-bubble">
       <div class="dot"></div>
       <div class="dot"></div>
       <div class="dot"></div>
     </div>`;

  msgs.appendChild(div);

  msgs.scrollTop = msgs.scrollHeight;
}


function hideTyping() {
  const t = document.getElementById('typing');

  if (t) t.remove();
}


function clearChat() {
  if (!confirm('Clear the entire conversation?')) return;

  history = [];

  document.getElementById('messages').innerHTML = '';

  addMessage(
    'bot',
    'Chat cleared. How can I help you?'
  );
}


/*
 * Maximum number of messages kept in browser memory.
 */
const MAX_HISTORY_MESSAGES = 20;

/*
 * Maximum question size sent to backend.
 */
const MAX_MESSAGE_LENGTH = 4000;


/*
 * Main secure frontend → backend request.
 */
async function sendMessage() {
  if (loading) return;

  const input =
    document.getElementById('input');

  const sendBtn =
    document.getElementById('send');

  const text =
    input.value.trim();


  if (!text) return;


  if (text.length > MAX_MESSAGE_LENGTH) {
    addMessage(
      'bot',
      `Please keep your question below ${MAX_MESSAGE_LENGTH} characters.`
    );

    return;
  }


  input.value = '';
  input.style.height = 'auto';

  addMessage('user', text);

  history.push({
    role: 'user',
    content: text
  });


  if (history.length > MAX_HISTORY_MESSAGES) {
    history = history.slice(
      -MAX_HISTORY_MESSAGES
    );
  }


  loading = true;
  sendBtn.disabled = true;

  showTyping();


  /*
   * IMPORTANT:
   *
   * Never put secret API keys here.
   *
   * The browser talks only to your FastAPI backend.
   */
  const API_BASE =
    window.API_BASE_URL ||
    (window.location.protocol === 'file:'
      ? localStorage.getItem('api_base_url') || 'http://127.0.0.1:8000/api'
      : '/api');


  /*
   * Basic URL safety check.
   *
   * In production, set API_BASE_URL from your trusted
   * application configuration instead of allowing arbitrary
   * localStorage values.
   */
  let apiURL;

  try {
    apiURL = new URL(
      `${API_BASE}/chat`,
      window.location.href
    );
  } catch (error) {
    hideTyping();

    addMessage(
      'bot',
      '⚠️ Invalid backend configuration.'
    );

    loading = false;
    sendBtn.disabled = false;

    return;
  }


  /*
   * Don't allow file:// or arbitrary insecure remote API
   * endpoints from the browser configuration.
   */
  const allowedHosts = [
    'localhost',
    '127.0.0.1'
  ];


  const isLocalDevelopment =
    allowedHosts.includes(apiURL.hostname);


  if (
    !isLocalDevelopment &&
    apiURL.protocol !== 'https:'
  ) {
    hideTyping();

    addMessage(
      'bot',
      '⚠️ Secure HTTPS connection required.'
    );

    loading = false;
    sendBtn.disabled = false;

    return;
  }


  /*
   * Abort slow/hanging requests.
   */
  const controller =
    new AbortController();

  const timeout =
    setTimeout(
      () => controller.abort(),
      120000
    );


  // Attempt fast real-time streaming first
  try {
    const streamURL = new URL(`${API_BASE}/chat/stream`, window.location.href);
    const streamResponse = await fetch(streamURL.toString(), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream'
      },
      body: JSON.stringify({
        messages: history,
        language: activeLang,
        topic: activeTopic
      }),
      signal: controller.signal
    });

    if (streamResponse.ok && streamResponse.body) {
      hideTyping();
      const msgs = document.getElementById('messages');
      const div = document.createElement('div');
      div.className = 'msg bot';
      const av = document.createElement('div');
      av.className = 'avatar bot-avatar';
      av.textContent = 'LA';
      const group = document.createElement('div');
      group.className = 'msg-group';
      const bub = document.createElement('div');
      bub.className = 'bubble';
      group.appendChild(bub);
      div.appendChild(av);
      div.appendChild(group);
      msgs.appendChild(div);

      const reader = streamResponse.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let replyText = '';
      let streamSources = [];
      let streamLegalIntent = false;
      let streamDone = false;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const raw = line.slice(6).trim();
            if (!raw) continue;
            try {
              const event = JSON.parse(raw);
              if (event.type === 'sources') {
                streamSources = event.sources || [];
                streamLegalIntent = event.legal_intent;
              } else if (event.type === 'token') {
                replyText += event.token;
                // During streaming: always show plain text so partial tokens
                // don't trigger empty 4-cell placeholder cards.
                // The final 4-cell layout is applied only after 'done'.
                bub.innerHTML = formatMarkdownMini(replyText);
                msgs.scrollTop = msgs.scrollHeight;
              } else if (event.type === 'done') {
                streamDone = true;
                // Now apply final rendering: 4-cell for legal, plain for chat
                bub.innerHTML = formatBotText(replyText);
                msgs.scrollTop = msgs.scrollHeight;
              }
            } catch (e) {}
          }
        }
      }
      // Fallback final render in case 'done' event was not received
      if (!streamDone && replyText.trim()) {
        bub.innerHTML = formatBotText(replyText);
      }

      if (replyText.trim()) {
        const sourceBox = buildSourceBox(streamSources, streamLegalIntent);
        if (sourceBox) group.appendChild(sourceBox);
        const actions = buildMessageActions(replyText);
        if (actions) group.appendChild(actions);

        history.push({ role: 'assistant', content: replyText });
        if (history.length > MAX_HISTORY_MESSAGES) {
          history = history.slice(-MAX_HISTORY_MESSAGES);
        }
        if (typeof autoSave === 'function') autoSave();
        loading = false;
        sendBtn.disabled = false;
        clearTimeout(timeout);
        return;
      }
      div.remove();
    }
  } catch (streamErr) {
    console.warn('Streaming response not available, using standard request:', streamErr);
  }

  try {
    const response = await fetch(
      apiURL.toString(),
      {
        method: 'POST',

        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json'
        },

        /*
         * SECURITY:
         *
         * We send the conversation.
         *
         * The backend should NOT trust the "system"
         * value as an authorization/security boundary.
         */
        body: JSON.stringify({
          messages: history,
          language: activeLang,
          topic: activeTopic
        }),

        signal: controller.signal
      }
    );


    /*
     * Limit unexpectedly huge responses.
     */
    const contentLength =
      response.headers.get('content-length');

    if (
      contentLength &&
      Number(contentLength) > 2_000_000
    ) {
      throw new Error(
        'Server response is too large.'
      );
    }


    const data =
      await response.json();


    if (!response.ok) {
      throw new Error(
        data.detail ||
        'The legal AI service returned an error.'
      );
    }


    const reply =
      typeof data.reply === 'string'
        ? data.reply
        : 'Sorry, I could not process that. Please try again.';


    const sources =
      Array.isArray(data.sources)
        ? data.sources
        : [];


    /*
     * Keep only the assistant text in conversation history.
     * Source metadata doesn't need to be sent back to the LLM.
     */
    history.push({
      role: 'assistant',
      content: reply
    });


    if (
      history.length >
      MAX_HISTORY_MESSAGES
    ) {
      history = history.slice(
        -MAX_HISTORY_MESSAGES
      );
    }


    hideTyping();

    addMessage(
      'bot',
      reply,
      sources,
      data.legal_intent === true
    );


    if (
      typeof autoSave === 'function'
    ) {
      autoSave();
    }


  } catch (error) {
    hideTyping();


    if (
      error.name === 'AbortError'
    ) {
      addMessage(
        'bot',
        '⚠️ The request took too long. Please try again.'
      );
    } else {
      addMessage(
        'bot',
        '⚠️ Unable to reach the Legal Aid service. Please make sure the backend and Ollama are running.'
      );
    }


    console.error(
      'Legal AI request error:',
      error
    );


  } finally {
    clearTimeout(timeout);

    loading = false;

    sendBtn.disabled = false;
  }
}


// ── Voice ──

const SpeechRecognition =
  window.SpeechRecognition ||
  window.webkitSpeechRecognition;

let recognition = null;
let isRecording = false;
let voiceMode = false;

// Restore after `recognition` is initialized because setLang also updates its locale.
const savedLanguage = localStorage.getItem('preferred_language');
if (savedLanguage && LANG_INSTRUCTIONS[savedLanguage]) setLang(savedLanguage);


if (SpeechRecognition) {
  recognition =
    new SpeechRecognition();

  recognition.continuous = false;
  recognition.interimResults = true;
  const recognitionLocales = {
    en: 'en-IN', hi: 'hi-IN', ta: 'ta-IN', te: 'te-IN',
    bn: 'bn-IN', mr: 'mr-IN', gu: 'gu-IN', kn: 'kn-IN'
  };
  recognition.lang = recognitionLocales[activeLang] || 'en-IN';


  recognition.onresult = (e) => {
    const transcript =
      Array.from(e.results)
        .map(r => r[0].transcript)
        .join('');

    const input =
      document.getElementById('input');

    input.value = transcript;

    resize(input);
  };


  recognition.onend = () => {
    isRecording = false;

    document
      .getElementById('voice-btn')
      .classList
      .remove('recording');

    document
      .getElementById('voice-status')
      .textContent = '';

    const text =
      document
        .getElementById('input')
        .value
        .trim();

    if (text) {
      sendMessage();
    }
  };


  recognition.onerror = (e) => {
    isRecording = false;

    document
      .getElementById('voice-btn')
      .classList
      .remove('recording');

    document
      .getElementById('voice-status')
      .textContent =
        e.error === 'not-allowed'
          ? '⚠️ Microphone access denied'
          : '⚠️ Voice error: ' + e.error;
  };
}


function toggleVoice() {
  if (!recognition) return;


  if (isRecording) {
    recognition.stop();
    voiceMode = false;

  } else {
    voiceMode = true;
    isRecording = true;

    document
      .getElementById('voice-btn')
      .classList
      .add('recording');

    document
      .getElementById('voice-status')
      .textContent =
        '🎤 Listening… speak your question';

    recognition.start();
  }
}


function speakReply(text) {
  if (!window.speechSynthesis) return;

  const clean =
    text
      .replace(/#{1,6}\s*/g, '')        // strip ### headers
      .replace(/\[LAW:\s*(.*?)\]/g, '$1')
      .replace(/\*\*(.*?)\*\*/g, '$1')
      .replace(/\*(.*?)\*/g, '$1')
      .replace(/`+/g, '')               // strip code ticks
      .replace(/\n{2,}/g, '. ')         // paragraph breaks → pause
      .replace(/\n/g, ' ')
      .trim();


  const map = {
    en: 'en-IN',
    hi: 'hi-IN',
    ta: 'ta-IN',
    te: 'te-IN',
    bn: 'bn-IN',
    mr: 'mr-IN',
    gu: 'gu-IN',
    kn: 'kn-IN'
  };


  const utterance =
    new SpeechSynthesisUtterance(clean);

  utterance.lang =
    map[activeLang] || 'en-IN';

  utterance.rate = 0.92;

  window.speechSynthesis.cancel();

  window.speechSynthesis.speak(
    utterance
  );
}
