/**
 * static/js/jeevan_setu_rag_chatbot.js
 *
 * Shared Frontend Module for the Jeevan Setu Agentic Hybrid Multimodal RAG Chatbot.
 * Used by both:
 *   - Doctor Patient Summary AI Page (/Doctor/Doctor_patient_summary_ai/Doctor_patient_summary_ai.html)
 *   - Nurse Patient Summary AI Page  (/Nurse/Nurse_patient_summary_ai/Nurse_patient_summary_ai.html)
 *
 * Connects to centralized Flask RAG endpoints:
 *   - GET  /chatbot/patients
 *   - POST /chatbot/message & /api/v1/chatbot/message
 *   - GET  /chatbot/patient/<id>/summary
 *   - GET  /chatbot/patients/search
 *   - GET  /chatbot/history/<id> & /chatbot/history
 *   - POST /chatbot/image/upload & /api/v1/chatbot/image/upload
 *   - GET  /chatbot/patient/<id>/images
 */

(function (window) {
    'use strict';

    // ─────────────────────────────────────────────────────────────────────────
    // 1. STATE & CONFIGURATION
    // ─────────────────────────────────────────────────────────────────────────
    let chatbotConfig = {
        role: 'doctor', // 'doctor' | 'nurse'
        storagePatientKey: 'jeevan_setu_active_patient_id'
    };

    let chatMode = 'patient'; // 'patient' | 'general'
    let authorizedPatients = [];
    let activePatientId = null;
    let activePatientData = null;
    let voiceReadoutEnabled = false;
    let isSending = false;
    let debounceTimer = null;
    let stagedImageFile = null;
    let stagedImagePreviewUrl = null;
    let activeChatImageContext = null;
    let lastFailedRequest = null;
    let clientConversationHistory = {};
    let activeConversationId = null;
    let isStartingNewChat = false;

    function generateClientConversationId() {
        return `conv-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
    }

    let aiConnectionState = {
        status: 'unknown',
        status_label: 'Checking AI Status...',
        configured: false,
        verified_reachable: false,
        demo_mode_active: false,
        primary_model: null,
        last_working_model: null,
        image_model_available: false,
        fallback_available: false
    };

    function getHistoryScopeKey() {
        const pidPart = chatMode === 'patient' ? String(activePatientId || 'none') : 'general';
        return `${chatMode}:${pidPart}`;
    }

    function getScopedConversationHistory() {
        const key = getHistoryScopeKey();
        const turns = clientConversationHistory[key];
        return Array.isArray(turns) ? turns.slice(-4) : [];
    }

    function pushScopedConversationTurn(userMsg, botMsg) {
        const u = (userMsg || '').trim();
        const b = (botMsg || '').trim();
        if (!u || !b) return;
        const key = getHistoryScopeKey();
        if (!Array.isArray(clientConversationHistory[key])) {
            clientConversationHistory[key] = [];
        }
        clientConversationHistory[key].push({ user: u, bot: b });
        if (clientConversationHistory[key].length > 6) {
            clientConversationHistory[key] = clientConversationHistory[key].slice(-6);
        }
    }

    function formatFileSize(bytes) {
        if (!bytes || bytes === 0) return '0 B';
        const k = 1024;
        const sizes = ['B', 'KB', 'MB', 'GB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 2. DOM ELEMENT ACCESSORS
    // ─────────────────────────────────────────────────────────────────────────
    function el(id) {
        return document.getElementById(id);
    }

    function getAuthHeaders(includeJsonContentType = true) {
        const token =
            localStorage.getItem('jeevan_setu_token') ||
            sessionStorage.getItem('jeevan_setu_token') ||
            localStorage.getItem('token') ||
            '';
        const headers = {};
        if (includeJsonContentType) {
            headers['Content-Type'] = 'application/json';
        }
        if (token) {
            headers['Authorization'] = `Bearer ${token}`;
        }
        return headers;
    }

    function escapeHtml(string) {
        if (!string) return '';
        return String(string).replace(/[&<>"'`=\/]/g, function (s) {
            return {
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                '"': '&quot;',
                "'": '&#39;',
                '/': '&#x2F;',
                '`': '&#x60;',
                '=': '&#x3D;'
            }[s];
        });
    }

    function formatMarkdownBold(str) {
        return str
            .replace(/\*\*(.*?)\*\*/g, '<strong class="font-bold text-slate-900 dark:text-white">$1</strong>')
            .replace(/`(.*?)`/g, '<code class="bg-slate-100 dark:bg-slate-800 px-1 py-0.5 rounded text-blue-800 dark:text-cyan-300 font-mono text-[11px]">$1</code>');
    }

    function renderMarkdownTable(tableLines) {
        if (!Array.isArray(tableLines) || tableLines.length < 2) return '';
        const parsedRows = tableLines
            .map(row => row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim()))
            .filter(cells => cells.length > 0);
        if (parsedRows.length < 2) return '';

        const isSeparatorRow = cells => cells.every(c => /^:?-{2,}:?$/.test(c));
        let headerCells = parsedRows[0];
        let bodyRows = parsedRows.slice(1);
        if (isSeparatorRow(bodyRows[0])) {
            bodyRows = bodyRows.slice(1);
        }

        let html = '<div class="my-2 overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-700/80"><table class="min-w-full text-[11px] text-left border-collapse">';
        html += '<thead class="bg-slate-100 dark:bg-slate-800/90 text-slate-900 dark:text-cyan-300 font-bold border-b border-slate-200 dark:border-slate-700"><tr>';
        headerCells.forEach(cell => {
            html += `<th class="px-2.5 py-1.5 whitespace-nowrap">${formatMarkdownBold(escapeHtml(cell))}</th>`;
        });
        html += '</tr></thead><tbody class="divide-y divide-slate-200/70 dark:divide-slate-800">';
        bodyRows.forEach(rCells => {
            if (isSeparatorRow(rCells)) return;
            html += '<tr class="bg-white/70 dark:bg-slate-900/40 text-slate-700 dark:text-slate-200">';
            rCells.forEach(cell => {
                html += `<td class="px-2.5 py-1.5 align-top">${formatMarkdownBold(escapeHtml(cell))}</td>`;
            });
            html += '</tr>';
        });
        html += '</tbody></table></div>';
        return html;
    }

    function formatBotText(text) {
        if (!text) return '';
        if (text.includes('----------------------------------------')) {
            const parts = text.split('----------------------------------------');
            let html = '<div class="space-y-3 font-sans">';
            for (let i = 1; i < parts.length; i += 2) {
                const title = parts[i].trim();
                const body = (parts[i + 1] || '').trim();
                let headerColor = 'text-blue-900 bg-blue-50 border-blue-200 dark:text-cyan-200 dark:bg-blue-950/60 dark:border-blue-800';
                if (title.includes('ALERT') || title.includes('CRITICAL')) headerColor = 'text-red-900 bg-red-50 border-red-200 dark:text-red-200 dark:bg-red-950/60 dark:border-red-800';
                if (title.includes('RECOMMENDATION')) headerColor = 'text-indigo-900 bg-indigo-50 border-indigo-200 dark:text-indigo-200 dark:bg-indigo-950/60 dark:border-indigo-800';
                if (title.includes('TREND')) headerColor = 'text-teal-900 bg-teal-50 border-teal-200 dark:text-teal-200 dark:bg-teal-950/60 dark:border-teal-800';

                html += `
                    <div class="border border-slate-200 dark:border-slate-700 rounded-xl overflow-hidden bg-white dark:bg-slate-900/70 shadow-xs">
                        <div class="px-3.5 py-2 font-bold text-[11px] uppercase tracking-wider border-b ${headerColor} flex items-center justify-between">
                            <span>${escapeHtml(title)}</span>
                            <span class="material-symbols-outlined text-[15px] opacity-70">verified</span>
                        </div>
                        <div class="p-3 text-xs leading-relaxed text-slate-700 dark:text-slate-200 whitespace-pre-line font-medium">
                            ${formatMarkdownBold(escapeHtml(body))}
                        </div>
                    </div>
                `;
            }
            html += '</div>';
            return html;
        }

        const lines = text.split('\n');
        const outBlocks = [];
        let i = 0;
        while (i < lines.length) {
            const trimmed = lines[i].trim();
            if (!trimmed) {
                outBlocks.push('<div class="h-1"></div>');
                i++;
                continue;
            }
            // Detect pipe-delimited Markdown table block
            if (trimmed.startsWith('|') && trimmed.endsWith('|') && (i + 1) < lines.length && lines[i + 1].trim().startsWith('|')) {
                const tblLines = [];
                while (i < lines.length && lines[i].trim().startsWith('|') && lines[i].trim().endsWith('|')) {
                    tblLines.push(lines[i].trim());
                    i++;
                }
                const tblHtml = renderMarkdownTable(tblLines);
                if (tblHtml) {
                    outBlocks.push(tblHtml);
                    continue;
                }
            }
            if (trimmed.startsWith('•') || trimmed.startsWith('-') || (trimmed.startsWith('*') && !trimmed.startsWith('**') && !trimmed.endsWith('*'))) {
                outBlocks.push(`<div class="flex items-start gap-1.5 my-1 text-slate-700 dark:text-slate-200">
                            <span class="text-blue-600 dark:text-cyan-400 font-bold">•</span>
                            <span>${formatMarkdownBold(escapeHtml(trimmed.substring(1).trim()))}</span>
                        </div>`);
                i++;
                continue;
            }
            const numMatch = trimmed.match(/^(\d{1,2})\.\s+(.*)$/);
            if (numMatch) {
                outBlocks.push(`<div class="flex items-start gap-1.5 my-1 text-slate-700 dark:text-slate-200">
                            <span class="text-blue-600 dark:text-cyan-400 font-bold font-mono text-[11px] min-w-[16px]">${escapeHtml(numMatch[1])}.</span>
                            <span>${formatMarkdownBold(escapeHtml(numMatch[2].trim()))}</span>
                        </div>`);
                i++;
                continue;
            }
            if (trimmed.startsWith('#')) {
                outBlocks.push(`<p class="font-bold text-blue-950 dark:text-cyan-300 text-sm mt-2 mb-1">${formatMarkdownBold(escapeHtml(trimmed.replace(/^#+\s*/, '')))}</p>`);
                i++;
                continue;
            }
            outBlocks.push(`<p class="my-1 text-slate-700 dark:text-slate-200">${formatMarkdownBold(escapeHtml(trimmed))}</p>`);
            i++;
        }
        return outBlocks.join('');
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 3. COMPACT SOURCE REFERENCES RENDERER (ChromaDB + MySQL Citations)
    // ─────────────────────────────────────────────────────────────────────────
    function renderSourceReferencesHtml(data) {
        if (!data || typeof data !== 'object') return '';
        if (data.response_type === 'image_qa') return '';

        // General Chat is strictly LLM-only: never display ChromaDB or MySQL source references
        if (chatMode === 'general' || data.mode === 'general' || data.chat_mode === 'general') {
            return '';
        }

        const ragSources = Array.isArray(data.rag_sources) ? data.rag_sources : [];
        const mysqlSources = Array.isArray(data.mysql_sources) ? data.mysql_sources : [];

        if (ragSources.length === 0 && mysqlSources.length === 0) {
            return '';
        }

        let html = `
            <div class="mt-3 pt-2.5 border-t border-slate-200/80 dark:border-slate-800/80 space-y-2" data-testid="chatbot-source-references">
                <div class="flex items-center justify-between">
                    <span class="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-cyan-400/80 flex items-center gap-1.5">
                        <span class="material-symbols-outlined text-[14px] text-blue-600 dark:text-cyan-400">verified</span>
                        Verified Clinical Source References
                    </span>
                    <span class="text-[10px] text-slate-400 dark:text-slate-400 font-mono">
                        ${mysqlSources.length > 0 ? `${mysqlSources.length} MySQL Verified` : ''}${mysqlSources.length > 0 && ragSources.length > 0 ? ' • ' : ''}${ragSources.length > 0 ? `${ragSources.length} ChromaDB SOPs` : ''}
                    </span>
                </div>
        `;

        // 1. MySQL Patient Fact Citations (Patient Chat mode only)
        if (mysqlSources.length > 0 && chatMode === 'patient') {
            html += `<div class="grid grid-cols-1 sm:grid-cols-2 gap-2" data-testid="mysql-source-citations">`;
            mysqlSources.slice(0, 4).forEach(src => {
                const rawField = src.field || 'Patient Record';
                let displayField = rawField;
                let fieldIcon = 'database';
                if (rawField.toLowerCase().includes('diagnosis')) {
                    displayField = 'Documented Diagnosis';
                    fieldIcon = 'stethoscope';
                } else if (rawField.toLowerCase().includes('vital') || rawField.toLowerCase().includes('telemetry')) {
                    displayField = 'Bedside Telemetry';
                    fieldIcon = 'ecg_heart';
                } else if (rawField.toLowerCase().includes('ews')) {
                    displayField = 'Persisted EWS Score';
                    fieldIcon = 'speed';
                } else if (rawField.toLowerCase().includes('recommendation') || rawField.toLowerCase().includes('transfer')) {
                    displayField = 'Transfer Decision';
                    fieldIcon = 'swap_horiz';
                }

                const val = escapeHtml(src.value || '');
                const units = src.units ? ` (${escapeHtml(src.units)})` : '';
                const recAt = escapeHtml(src.recorded_at || 'Verified');
                const sourceId = escapeHtml(src.source || 'MySQL EHR');
                html += `
                    <div class="bg-blue-50/70 dark:bg-blue-950/30 border border-blue-200/80 dark:border-blue-500/25 rounded-xl p-2.5 text-[11px] text-slate-700 dark:text-slate-300 transition-all hover:border-blue-400 dark:hover:border-cyan-500/40">
                        <div class="flex items-center justify-between font-bold text-blue-900 dark:text-cyan-300 mb-1">
                            <span class="flex items-center gap-1">
                                <span class="material-symbols-outlined text-[13px] text-blue-600 dark:text-cyan-400">${fieldIcon}</span>
                                ${escapeHtml(displayField)}
                            </span>
                            <span class="text-[9px] font-mono bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-cyan-200 px-1.5 py-0.5 rounded border border-blue-200/50 dark:border-blue-700/50">${sourceId}</span>
                        </div>
                        <div class="text-slate-800 dark:text-slate-100 font-medium leading-snug">${val}${units}</div>
                        <div class="text-[9px] text-slate-400 dark:text-slate-500 flex items-center gap-1 mt-1.5 font-mono">
                            <span class="material-symbols-outlined text-[11px]">schedule</span> ${recAt}
                        </div>
                    </div>
                `;
            });
            html += `</div>`;
        }

        // 2. ChromaDB Hospital Knowledge Citations
        if (ragSources.length > 0) {
            html += `<div class="space-y-2" data-testid="chromadb-source-citations">`;
            ragSources.slice(0, 3).forEach(src => {
                const docTitle = escapeHtml(src.document_title || src.source_file || 'Hospital Clinical Guideline');
                const sourceFile = escapeHtml(src.source_file || src.source || 'knowledge_base');
                const locParts = [];
                if (src.document_version) locParts.push(`v${escapeHtml(src.document_version)}`);
                if (src.section) locParts.push(escapeHtml(src.section));
                if (src.page_number) locParts.push(`Page ${escapeHtml(src.page_number)}`);
                const locLabel = locParts.length > 0 ? locParts.join(' • ') : sourceFile;
                const orgBadge = src.organization ? `<span class="text-[9px] text-purple-700 dark:text-purple-300 font-medium">${escapeHtml(src.organization)}${src.publication_date ? ' (' + escapeHtml(src.publication_date) + ')' : ''}</span>` : '';
                const category = escapeHtml((src.category || 'clinical_guideline').replace(/_/g, ' ').toUpperCase());
                const excerpt = escapeHtml(src.excerpt || '');
                html += `
                    <div class="bg-purple-50/60 dark:bg-purple-950/30 border border-purple-200/80 dark:border-purple-500/25 rounded-xl p-2.5 text-[11px] text-slate-700 dark:text-slate-300 transition-all hover:border-purple-400 dark:hover:border-purple-500/40">
                        <div class="flex flex-wrap items-center justify-between gap-1 mb-1">
                            <span class="font-bold text-purple-950 dark:text-purple-300 flex items-center gap-1.5">
                                <span class="material-symbols-outlined text-[14px] text-purple-600 dark:text-purple-400">menu_book</span>
                                ${docTitle}
                            </span>
                            <div class="flex items-center gap-1.5 flex-wrap">
                                <span class="px-1.5 py-0.5 bg-purple-100 dark:bg-purple-900/60 text-purple-800 dark:text-purple-200 rounded font-bold text-[9px] border border-purple-200/50 dark:border-purple-700/50">${category}</span>
                                <span class="px-1.5 py-0.5 bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300 rounded font-mono text-[9px] border border-slate-300 dark:border-slate-700">${locLabel}</span>
                            </div>
                        </div>
                        ${orgBadge ? `<div class="mb-1">${orgBadge}</div>` : ''}
                        ${excerpt ? `<p class="mt-1 text-[11px] text-slate-600 dark:text-slate-400 italic leading-relaxed">"${excerpt}"</p>` : ''}
                    </div>
                `;
            });
            html += `</div>`;
        }

        html += `</div>`;
        return html;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 4. MESSAGE RENDERING & VOICE READOUT
    // ─────────────────────────────────────────────────────────────────────────
    function toggleSpeechReadout() {
        voiceReadoutEnabled = !voiceReadoutEnabled;
        const voiceIcon = el('voice-icon');
        if (voiceReadoutEnabled) {
            if (voiceIcon) {
                voiceIcon.textContent = 'volume_up';
                voiceIcon.classList.add('text-blue-600');
            }
            speakText('Voice readout enabled. Dr. Setu will brief you aloud.');
        } else {
            if (voiceIcon) {
                voiceIcon.textContent = 'volume_off';
                voiceIcon.classList.remove('text-blue-600');
            }
            if ('speechSynthesis' in window) window.speechSynthesis.cancel();
        }
    }

    function speakText(text) {
        if (!voiceReadoutEnabled || !('speechSynthesis' in window)) return;
        window.speechSynthesis.cancel();
        const clean = String(text || '').replace(/[*#`•\-_]/g, ' ').replace(/\s+/g, ' ');
        const utterance = new SpeechSynthesisUtterance(clean);
        utterance.rate = 1.05;
        utterance.pitch = 1.0;
        window.speechSynthesis.speak(utterance);
    }

    function appendMessage(sender, text, data = null) {
        const chatMessages = el('chat-messages');
        if (!chatMessages) return;

        const row = document.createElement('div');
        row.className = sender === 'user' ? 'flex justify-end' : 'flex items-start gap-3';

        if (sender === 'user') {
            let userImgHtml = '';
            if (data && data.imagePreviewUrl) {
                userImgHtml = `
                    <div class="mb-2 rounded-lg overflow-hidden border border-blue-400/40 bg-blue-900/40">
                        <img src="${escapeHtml(data.imagePreviewUrl)}" alt="Attached Image" class="max-h-48 rounded-lg object-contain cursor-pointer hover:opacity-95" onclick="window.open('${escapeHtml(data.imagePreviewUrl)}', '_blank')" />
                        <div class="px-2 py-1 text-[10px] text-blue-100 flex items-center justify-between">
                            <span class="truncate">${escapeHtml(data.imageName || 'Clinical Image')}</span>
                            <span>${escapeHtml(data.imageSize || '')}</span>
                        </div>
                    </div>
                `;
            }
            row.innerHTML = `
                <div class="chat-bubble-user px-4 py-2.5 max-w-xl text-xs font-medium leading-relaxed shadow-sm">
                    ${userImgHtml}
                    ${text ? `<div class="whitespace-pre-wrap">${escapeHtml(text)}</div>` : ''}
                </div>
            `;
        } else {
            const isErrorBubble = Boolean(data && data.is_error);
            const isSimulatedBubble = Boolean(data && (data.simulated || data.demo_mode));
            const isCachedBubble = Boolean(data && data.cached);
            const isLiveAiBubble = Boolean(data && !isErrorBubble && !isSimulatedBubble && data.response_source === 'openrouter_ai');

            if (isErrorBubble) {
                const canRetry = data.can_retry !== false && Boolean(lastFailedRequest);
                const errCategory = escapeHtml(data.error_category || 'provider_unavailable');
                const errCode = data.http_status ? Number(data.http_status) : null;
                let bannerTitle = 'AI Service Unavailable — Not an AI Clinical Response';
                if (errCode === 429 || data.error_category === 'rate_limited') {
                    bannerTitle = 'AI Service Rate Limited (HTTP 429) — Not an AI Clinical Response';
                } else if (errCode === 401 || data.error_category === 'auth_error' || data.error_category === 'auth_error_401') {
                    bannerTitle = 'AI Provider Authentication Error (HTTP 401) — Not an AI Clinical Response';
                } else if (errCode === 502) {
                    bannerTitle = 'AI Provider Bad Gateway (HTTP 502) — Not an AI Clinical Response';
                }
                const diagParts = [];
                if (data.requested_model) diagParts.push(`Model: ${escapeHtml(data.requested_model)}`);
                if (data.provider_name) diagParts.push(`Provider: ${escapeHtml(data.provider_name)}`);
                if (data.http_status) diagParts.push(`HTTP ${escapeHtml(String(data.http_status))}`);
                const diagHtml = diagParts.length > 0 ? `
                    <div class="text-[10px] font-mono text-rose-700/90 dark:text-rose-300/90 pt-1">
                        ${diagParts.join(' · ')}
                    </div>
                ` : '';
                const retryBtnHtml = canRetry ? `
                    <div class="mt-2.5 pt-2 border-t border-rose-200/80 dark:border-rose-800/60 flex items-center justify-between gap-2">
                        <span class="text-[10px] text-rose-600 dark:text-rose-300 font-medium">Your question was preserved for retry.</span>
                        <button type="button" onclick="retryLastChatRequest()" data-testid="chatbot-retry-btn"
                            class="px-2.5 py-1 rounded-lg text-[11px] font-bold bg-rose-600 hover:bg-rose-700 text-white shadow-xs flex items-center gap-1 transition-colors cursor-pointer">
                            <span class="material-symbols-outlined text-[13px]">refresh</span>
                            <span>Retry</span>
                        </button>
                    </div>
                ` : '';

                row.innerHTML = `
                    <div class="w-9 h-9 rounded-full bg-rose-600 text-white flex items-center justify-center font-bold text-xs flex-shrink-0 shadow-sm border-2 border-white">
                        <span class="material-symbols-outlined text-lg">cloud_off</span>
                    </div>
                    <div data-testid="chatbot-error-bubble" data-error-category="${errCategory}"
                         class="p-4 shadow-sm max-w-2xl text-xs leading-relaxed rounded-2xl bg-rose-50 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-700/70 text-rose-900 dark:text-rose-100 space-y-1.5">
                        <div class="flex items-center justify-between gap-2 pb-1 border-b border-rose-200/70 dark:border-rose-800/60">
                            <span class="text-[10px] font-bold uppercase tracking-wider text-rose-700 dark:text-rose-300 flex items-center gap-1">
                                <span class="material-symbols-outlined text-[14px]">warning</span>
                                ${bannerTitle}
                            </span>
                        </div>
                        <div class="text-xs font-medium text-rose-900 dark:text-rose-100">
                            ${formatBotText(text)}
                        </div>
                        ${diagHtml}
                        ${retryBtnHtml}
                    </div>
                `;
                chatMessages.appendChild(row);
                chatMessages.scrollTop = chatMessages.scrollHeight;
                return;
            }

            let provenanceBannerHtml = '';
            if (isSimulatedBubble) {
                provenanceBannerHtml = `
                    <div data-testid="chatbot-simulated-badge"
                         class="mb-2 px-2.5 py-1 rounded-lg bg-amber-100 dark:bg-amber-950/60 border border-amber-300 dark:border-amber-700/70 text-amber-900 dark:text-amber-200 text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5">
                        <span class="material-symbols-outlined text-[13px]">science</span>
                        <span>Simulated Demo Response — Not Live AI</span>
                    </div>
                `;
            } else if (isCachedBubble) {
                provenanceBannerHtml = `
                    <div data-testid="chatbot-cached-badge"
                         class="mb-2 px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5">
                        <span class="material-symbols-outlined text-[13px]">history</span>
                        <span>Cached Response</span>
                    </div>
                `;
            } else if (isLiveAiBubble) {
                const actualMdl = data.actual_model ? String(data.actual_model) : '';
                const reqMdl = data.requested_model ? String(data.requested_model) : '';
                const hasMismatch = Boolean(data.model_mismatch || (actualMdl && reqMdl && actualMdl !== reqMdl));
                const mdlBadge = actualMdl ? ` (${escapeHtml(actualMdl)})` : '';
                const mismatchHtml = hasMismatch
                    ? `<span class="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-700 text-[9px] font-bold">Model Mismatch: requested ${escapeHtml(reqMdl)}</span>`
                    : '';
                provenanceBannerHtml = `
                    <div data-testid="chatbot-live-ai-badge"
                         class="mb-1.5 flex flex-wrap items-center gap-1 text-[10px] font-semibold text-emerald-700 dark:text-emerald-400">
                        <span class="material-symbols-outlined text-[13px]">verified</span>
                        <span>Live AI Response${mdlBadge}</span>
                        ${mismatchHtml}
                    </div>
                `;
            }

            let formattedContent = provenanceBannerHtml + formatBotText(text);

            // Multimodal image display badge/card
            if (data && data.image) {
                const imgUrl = data.image.image_url || (data.image.patient_image_id ? `/chatbot/image/${data.image.patient_image_id}/view` : (data.image.image_id ? `/chatbot/image/${data.image.image_id}/view` : ''));
                if (imgUrl) {
                    const imgTitle = data.image.title || 'Clinical Image';
                    const imgType = (data.image.image_type || 'image').toUpperCase();
                    const dim = data.image.width && data.image.height ? `${data.image.width}×${data.image.height} px` : '';
                    formattedContent = `
                        <div class="mb-3 p-2 bg-slate-50 border border-slate-200 rounded-xl max-w-md">
                            <div class="flex items-center justify-between text-[11px] font-bold text-slate-700 mb-1.5 px-1">
                                <span class="truncate">${escapeHtml(imgTitle)}</span>
                                <span class="text-[9px] font-mono px-1.5 py-0.5 rounded bg-blue-100 text-blue-800">${escapeHtml(imgType)}</span>
                            </div>
                            <div class="relative rounded-lg overflow-hidden border border-slate-200 bg-slate-900/5 group">
                                <img src="${imgUrl}" alt="${escapeHtml(imgTitle)}" class="max-h-56 w-full object-contain mx-auto rounded-lg transition-transform group-hover:scale-[1.01]" />
                                <a href="${imgUrl}" target="_blank" class="absolute bottom-1.5 right-1.5 bg-slate-900/70 hover:bg-slate-900 text-white text-[10px] px-2 py-0.5 rounded-md flex items-center gap-1 backdrop-blur-xs transition-colors">
                                    <span class="material-symbols-outlined text-[12px]">fullscreen</span> Expand
                                </a>
                            </div>
                            ${dim ? `<div class="text-[9px] text-slate-400 mt-1 px-1 font-mono">${escapeHtml(dim)}</div>` : ''}
                        </div>
                    ` + formattedContent;
                }
            }

            // Disambiguation selection cards
            if (data && Array.isArray(data.candidates) && data.candidates.length > 0) {
                let cardsHtml = '<div class="grid grid-cols-1 md:grid-cols-2 gap-2.5 mt-3">';
                data.candidates.forEach(c => {
                    const pid = c.patient_id || c.id;
                    cardsHtml += `
                        <div onclick="selectPatientById(${pid})"
                             class="p-3 bg-slate-50 hover:bg-blue-50/80 border border-slate-200 hover:border-blue-400 rounded-xl cursor-pointer transition-all shadow-xs">
                            <div class="flex items-center justify-between">
                                <strong class="text-xs text-blue-900">${escapeHtml(c.name)}</strong>
                                <span class="text-[10px] font-mono bg-blue-100 text-blue-800 px-1.5 py-0.5 rounded font-bold">${escapeHtml(c.patient_code || 'JS-' + pid)}</span>
                            </div>
                            <div class="text-[11px] text-slate-600 mt-1">
                                Age: ${c.age || '--'} (${c.gender || '--'}) • Unit: <strong>${escapeHtml(c.ward_type || 'ICU')}</strong> (Bed ${escapeHtml(c.bed_number || 'N/A')})
                            </div>
                            <button class="mt-2 text-[10px] bg-blue-600 text-white font-bold px-2.5 py-1 rounded-md hover:bg-blue-700 shadow-xs flex items-center gap-1 cursor-pointer">
                                <span class="material-symbols-outlined text-[12px]">open_in_new</span> Select for Rounds
                            </button>
                        </div>
                    `;
                });
                cardsHtml += '</div>';
                formattedContent += cardsHtml;
            }

            if (data && data.intent === 'patient_found' && data.patient_id) {
                formattedContent += `
                    <div class="mt-3 flex gap-2">
                        <button onclick="confirmShowSummary(${data.patient_id})" class="bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold px-3 py-1.5 rounded-lg transition-colors shadow-sm flex items-center gap-1 cursor-pointer">
                            <span class="material-symbols-outlined text-[14px]">clinical_notes</span> Full Clinical Briefing
                        </button>
                        <button onclick="sendQuickAction('Current Vitals')" class="bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold px-3 py-1.5 rounded-lg transition-colors border border-slate-300 cursor-pointer">
                            Bedside Vitals Only
                        </button>
                    </div>
                `;
            }

            // Append compact source citations when returned by the RAG backend
            formattedContent += renderSourceReferencesHtml(data);

            row.innerHTML = `
                <div class="w-9 h-9 rounded-full bg-blue-600 text-white flex items-center justify-center font-bold text-xs flex-shrink-0 shadow-sm border-2 border-white">
                    <span class="material-symbols-outlined text-lg">stethoscope</span>
                </div>
                <div class="chat-bubble-doctor p-4.5 shadow-sm max-w-2xl text-xs text-slate-800 leading-relaxed space-y-2">
                    ${formattedContent}
                </div>
            `;

            if (sender === 'bot') {
                speakText(text);
            }
        }

        chatMessages.appendChild(row);
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 5. PATIENT DROPDOWN & RBAC AUTHORIZED PATIENT LOADING
    // ─────────────────────────────────────────────────────────────────────────
    function togglePatientDropdown(e) {
        if (e) e.stopPropagation();
        const dropdownMenu = el('patient-dropdown-menu');
        if (!dropdownMenu) return;
        if (dropdownMenu.classList.contains('hidden')) {
            openPatientDropdown();
        } else {
            closePatientDropdown();
        }
    }

    function openPatientDropdown() {
        const dropdownMenu = el('patient-dropdown-menu');
        const dropdownArrow = el('dropdown-arrow');
        const dropdownSearch = el('dropdown-patient-search');
        if (dropdownMenu) dropdownMenu.classList.remove('hidden');
        if (dropdownArrow) dropdownArrow.style.transform = 'rotate(180deg)';
        if (dropdownSearch) {
            dropdownSearch.value = '';
            dropdownSearch.focus();
        }
        renderPatientDropdown(authorizedPatients);
    }

    function closePatientDropdown() {
        const dropdownMenu = el('patient-dropdown-menu');
        const dropdownArrow = el('dropdown-arrow');
        if (dropdownMenu) dropdownMenu.classList.add('hidden');
        if (dropdownArrow) dropdownArrow.style.transform = 'rotate(0deg)';
    }

    async function loadAuthorizedPatients() {
        const listContainer = el('patient-dropdown-list');
        const quickPicks = el('patient-quick-picks');
        if (listContainer) {
            listContainer.innerHTML = `
                <div class="p-3 text-center text-xs text-slate-400 flex items-center justify-center gap-2">
                    <span class="material-symbols-outlined animate-spin text-sm text-blue-400">progress_activity</span>
                    <span>Loading authorized patients...</span>
                </div>
            `;
        }

        try {
            const res = await fetch('/chatbot/patients', { headers: getAuthHeaders() });
            if (res.status === 401) {
                throw new Error('Authentication required (401)');
            }
            if (!res.ok) {
                throw new Error(`HTTP ${res.status}`);
            }
            const data = await res.json();

            if (data.success && Array.isArray(data.patients) && data.patients.length > 0) {
                authorizedPatients = data.patients;
                renderPatientDropdown(authorizedPatients);

                if (quickPicks) {
                    const prefix = chatbotConfig.role === 'nurse' ? 'Assigned: ' : 'Examples: ';
                    const picks = authorizedPatients.slice(0, 3);
                    quickPicks.innerHTML = prefix + picks.map(p =>
                        `<button onclick="selectPatientById(${p.patient_id || p.id})" class="text-blue-600 font-bold hover:underline cursor-pointer">"${escapeHtml(p.name)}"</button>`
                    ).join(' • ');
                }

                const urlParams = new URLSearchParams(window.location.search);
                const urlPid = urlParams.get('patient_id') || urlParams.get('id');
                const urlMode = (urlParams.get('mode') || '').toLowerCase();
                const savedPid = sessionStorage.getItem(chatbotConfig.storagePatientKey);
                let initialPatient = null;
                if (urlPid) {
                    initialPatient = authorizedPatients.find(p => String(p.patient_id || p.id) === String(urlPid));
                }
                if (!initialPatient && savedPid) {
                    initialPatient = authorizedPatients.find(p => String(p.patient_id || p.id) === String(savedPid));
                }
                if (!initialPatient) {
                    initialPatient = authorizedPatients[0];
                }

                if (urlMode === 'general' && chatMode === 'general') {
                    // Preserve explicit General AI Chat launch mode (?mode=general) while keeping initial patient cached
                    if (initialPatient) {
                        activePatientId = initialPatient.patient_id || initialPatient.id;
                        activePatientData = initialPatient;
                    }
                } else {
                    selectPatient(initialPatient, false);
                }
            } else {
                authorizedPatients = [];
                const emptyLabel = chatbotConfig.role === 'nurse' ? 'No assigned patients available' : 'No patients available';
                if (listContainer) listContainer.innerHTML = `<div class="p-4 text-center text-xs text-slate-400">${emptyLabel}</div>`;
                if (el('bar-patient-name')) el('bar-patient-name').textContent = emptyLabel;
                if (el('bar-patient-code')) el('bar-patient-code').textContent = '--';
                if (el('bar-patient-ward')) el('bar-patient-ward').textContent = '--';
                if (el('bar-patient-bed')) el('bar-patient-bed').textContent = '--';
                if (el('bar-patient-ews')) {
                    el('bar-patient-ews').textContent = '--';
                    el('bar-patient-ews').className = 'px-2 py-0.5 rounded font-bold text-[11px] bg-slate-800 text-white';
                }
                if (el('bar-telemetry-time')) {
                    el('bar-telemetry-time').innerHTML = `<span class="material-symbols-outlined text-[13px]">schedule</span> Ready`;
                }
                if (quickPicks) quickPicks.textContent = 'No authorized patients found in database.';
            }
        } catch (err) {
            console.error('Failed to load authorized patients:', err);
            authorizedPatients = [];
            if (listContainer) listContainer.innerHTML = `<div class="p-4 text-center text-xs text-red-400 font-medium">Unable to load patients</div>`;
            if (el('bar-patient-name')) el('bar-patient-name').textContent = 'Unable to load patients';
            if (quickPicks) quickPicks.textContent = 'Unable to load patients from database.';
        }
    }

    function renderPatientDropdown(patientsList) {
        const listContainer = el('patient-dropdown-list');
        if (!listContainer) return;
        if (!patientsList || patientsList.length === 0) {
            const emptyLabel = chatbotConfig.role === 'nurse' ? 'No assigned patients available' : 'No patients available';
            listContainer.innerHTML = `<div class="p-4 text-center text-xs text-slate-400">${emptyLabel}</div>`;
            return;
        }

        let html = '';
        patientsList.forEach(p => {
            const pid = p.patient_id || p.id;
            const pCode = p.patient_code || `JS-${pid}`;
            const pName = escapeHtml(p.name);
            const ward = p.ward_type || p.ward_name || 'ICU';
            const bed = p.bed_number ? `Bed ${p.bed_number}` : 'No Bed';
            const ews = p.ews_score ?? 0;
            const risk = (p.ews_risk_level || p.risk_level || (ews >= 7 ? 'CRITICAL' : (ews >= 5 ? 'HIGH' : (ews >= 1 ? 'MEDIUM' : 'LOW')))).toUpperCase();

            let ewsBadgeClass = 'text-emerald-400 font-bold';
            if (risk === 'CRITICAL' || risk === 'HIGH' || ews >= 5) {
                ewsBadgeClass = 'text-red-400 font-bold';
            } else if (risk === 'MEDIUM' || ews >= 1) {
                ewsBadgeClass = 'text-amber-400 font-bold';
            }

            const isSelected = activePatientId && String(activePatientId) === String(pid);
            const bgClass = isSelected ? 'bg-blue-900/60 border-l-3 border-blue-400' : 'hover:bg-slate-800/80';

            html += `
                <div onclick="selectPatientById(${pid})"
                     class="p-2.5 ${bgClass} cursor-pointer flex items-center justify-between transition-colors">
                    <div class="min-w-0 pr-2">
                        <p class="text-xs font-bold text-white truncate">${pName}</p>
                        <p class="text-[10px] text-slate-400">${escapeHtml(pCode)} • ${escapeHtml(ward)} (${escapeHtml(bed)})</p>
                    </div>
                    <div class="text-right flex-shrink-0">
                        <span class="text-[10px] ${ewsBadgeClass}">EWS: ${ews}</span>
                        <p class="text-[9px] text-slate-400 font-semibold uppercase tracking-wider">${escapeHtml(risk)}</p>
                    </div>
                </div>
            `;
        });
        listContainer.innerHTML = html;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 6. QUICK ACTIONS & CHAT MODE SWITCHING (Patient Chat vs General Chat)
    // ─────────────────────────────────────────────────────────────────────────
    function renderQuickActions() {
        const container = el('quick-chips-container');
        const label = el('quick-actions-label');
        const uploadBtn = el('chat-image-upload-btn');
        if (!container) return;

        if (uploadBtn) {
            uploadBtn.disabled = false;
            uploadBtn.classList.remove('opacity-40', 'cursor-not-allowed');
            uploadBtn.title = chatMode === 'patient'
                ? 'Attach Clinical Image (ECG, X-Ray, Lab Sheet, Monitor Snapshot) for Active Patient'
                : 'Attach Medical Reference Image / Clinical Diagram for General Chat Analysis';
        }

        if (chatMode === 'patient') {
            if (label) label.innerHTML = `<span class="material-symbols-outlined text-[13px]">bolt</span> Clinical Handover:`;
            const protocolChipLabel = chatbotConfig.role === 'nurse' ? 'Nursing Escalation SOP' : 'Compare with ICU Protocol';
            container.innerHTML = `
                <button onclick="sendQuickAction('Current Vitals')" class="quick-chip bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-gray-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">ecg_heart</span> Current Vitals
                </button>
                <button onclick="sendQuickAction('Patient Summary')" class="quick-chip bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-gray-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">summarize</span> Full Summary
                </button>
                <button onclick="sendQuickAction('Vital Trends')" class="quick-chip bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-gray-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">trending_up</span> Longitudinal Trends
                </button>
                <button onclick="sendQuickAction('EWS & Score')" class="quick-chip bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-gray-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">speed</span> EWS & CSI Index
                </button>
                <button onclick="sendQuickAction('Transfer Recommendation')" class="quick-chip bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-gray-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">swap_horiz</span> Transfer Decision
                </button>
                <button onclick="sendQuickAction('Protocol Comparison')" class="quick-chip bg-purple-50 hover:bg-purple-100 text-purple-800 border border-purple-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">menu_book</span> ${protocolChipLabel}
                </button>
                <button onclick="sendQuickAction('Previous Decisions')" class="quick-chip bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-gray-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">history</span> Review History
                </button>
                <button onclick="sendQuickAction('Documented Condition')" class="quick-chip bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-gray-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">diagnosis</span> Documented Condition
                </button>
                <button onclick="openCustomTelemetryModal()" class="quick-chip bg-gradient-to-r from-blue-600 to-indigo-600 text-white hover:from-blue-700 hover:to-indigo-700 px-3.5 py-1 rounded-full text-xs font-bold flex items-center gap-1.5 flex-shrink-0 shadow-sm transition-all transform hover:scale-105 cursor-pointer">
                    <span class="material-symbols-outlined text-[15px]">science</span> ⚡ Custom Input / Simulator
                </button>
            `;
        } else {
            if (label) label.innerHTML = `<span class="material-symbols-outlined text-[13px]">psychology</span> General Clinical Knowledge (LLM-Only):`;
            container.innerHTML = `
                <button onclick="sendGeneralQuickPrompt('What are the normal vital signs for an adult?')" class="quick-chip bg-purple-50 hover:bg-purple-100 text-purple-800 border border-purple-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">vital_signs</span> Normal Vital Signs
                </button>
                <button onclick="sendGeneralQuickPrompt('What is Early Warning Score (EWS) and how is it defined?')" class="quick-chip bg-purple-50 hover:bg-purple-100 text-purple-800 border border-purple-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">speed</span> EWS Score Definition
                </button>
                <button onclick="sendGeneralQuickPrompt('What is the clinical difference between ICU and HDU care?')" class="quick-chip bg-purple-50 hover:bg-purple-100 text-purple-800 border border-purple-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">domain</span> ICU vs HDU Criteria
                </button>
                <button onclick="sendGeneralQuickPrompt('What are the clinical signs and red flags for sepsis?')" class="quick-chip bg-purple-50 hover:bg-purple-100 text-purple-800 border border-purple-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">warning</span> Sepsis Red Flags
                </button>
                <button onclick="sendGeneralQuickPrompt('What is hypertension and how is it classified?')" class="quick-chip bg-purple-50 hover:bg-purple-100 text-purple-800 border border-purple-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">favorite</span> Hypertension Criteria
                </button>
                <button onclick="sendGeneralQuickPrompt('What is the normal adult respiratory rate and what causes tachypnea?')" class="quick-chip bg-purple-50 hover:bg-purple-100 text-purple-800 border border-purple-200 px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1 flex-shrink-0 cursor-pointer">
                    <span class="material-symbols-outlined text-[14px]">air</span> Respiratory Physiology
                </button>
            `;
        }
    }

    function getAiArchitectureSummaryText(forGeneralMode) {
        const st = aiConnectionState.status;
        if (st === 'demo_mode' || aiConnectionState.demo_mode_active) {
            return forGeneralMode
                ? 'Simulated Demo Mode — Not Live AI'
                : 'MySQL EHR + ChromaDB • Simulated Demo Mode';
        }
        if (st === 'not_configured') {
            return forGeneralMode
                ? 'General Reference • AI Provider Not Configured'
                : 'MySQL EHR + ChromaDB • AI Not Configured';
        }
        if (st === 'auth_failed') {
            return forGeneralMode
                ? 'General Reference • AI Auth Failed'
                : 'MySQL EHR + ChromaDB • AI Auth Failed';
        }
        if (st === 'rate_limited') {
            return forGeneralMode
                ? 'General Reference • AI Rate-Limited'
                : 'MySQL EHR + ChromaDB • AI Rate-Limited';
        }
        if (st === 'model_unavailable' || st === 'provider_unavailable') {
            return forGeneralMode
                ? 'General Reference • AI Temporarily Unavailable'
                : 'MySQL EHR + ChromaDB • AI Unavailable';
        }
        if (st === 'reachable' && aiConnectionState.verified_reachable) {
            const activeMdl = aiConnectionState.last_working_model || aiConnectionState.primary_model || '';
            const shortMdl = activeMdl ? String(activeMdl).split('/').pop().replace(':free', '') : 'Live AI';
            return forGeneralMode
                ? `General Knowledge • Live AI (${shortMdl})`
                : `ChromaDB + MySQL EHR • Live AI (${shortMdl})`;
        }
        if (st === 'configured_unverified' || aiConnectionState.configured) {
            return forGeneralMode
                ? 'General Reference • OpenRouter Configured'
                : 'ChromaDB + MySQL EHR • OpenRouter Configured';
        }
        return forGeneralMode
            ? 'Standalone Medical Reference • Checking AI...'
            : 'MySQL EHR + ChromaDB • Checking AI...';
    }

    function renderAiConnectionPill() {
        const pill = el('ai-connection-status-pill');
        if (!pill) return;

        const st = aiConnectionState.status;
        let icon = 'sync';
        let label = aiConnectionState.status_label || 'Checking AI...';
        let cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-slate-800/80 text-slate-300 border border-slate-700 flex items-center gap-1 cursor-pointer transition-colors';

        if (st === 'reachable' && aiConnectionState.verified_reachable) {
            icon = 'check_circle';
            label = 'AI Connected';
            cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-950/70 text-emerald-300 border border-emerald-600/60 flex items-center gap-1 cursor-pointer transition-colors';
        } else if (st === 'configured_unverified') {
            icon = 'cloud_sync';
            label = 'AI Configured';
            cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-cyan-950/70 text-cyan-300 border border-cyan-700/60 flex items-center gap-1 cursor-pointer transition-colors';
        } else if (st === 'demo_mode') {
            icon = 'science';
            label = 'Simulated Demo';
            cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-amber-950/70 text-amber-300 border border-amber-600/60 flex items-center gap-1 cursor-pointer transition-colors';
        } else if (st === 'not_configured') {
            icon = 'key_off';
            label = 'AI Not Configured';
            cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-amber-950/70 text-amber-300 border border-amber-700/60 flex items-center gap-1 cursor-pointer transition-colors';
        } else if (st === 'auth_failed') {
            icon = 'gpp_bad';
            label = 'AI Auth Failed';
            cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-rose-950/80 text-rose-300 border border-rose-600/70 flex items-center gap-1 cursor-pointer transition-colors';
        } else if (st === 'rate_limited') {
            icon = 'hourglass_top';
            label = 'AI Rate-Limited';
            cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-amber-950/80 text-amber-300 border border-amber-600/70 flex items-center gap-1 cursor-pointer transition-colors';
        } else if (st === 'model_unavailable' || st === 'provider_unavailable') {
            icon = 'cloud_off';
            label = 'AI Unavailable';
            cls = 'px-2 py-0.5 rounded text-[10px] font-bold bg-rose-950/70 text-rose-300 border border-rose-700/60 flex items-center gap-1 cursor-pointer transition-colors';
        }

        pill.className = cls;
        pill.dataset.aiStatus = st || 'unknown';
        pill.innerHTML = `<span class="material-symbols-outlined text-[12px]">${icon}</span><span>${escapeHtml(label)}</span>`;
    }

    async function fetchAiConnectionStatus(verify = false) {
        const suffix = verify ? '?verify=true' : '';
        try {
            let res;
            try {
                res = await fetch(`/chatbot/status${suffix}`, { headers: getAuthHeaders() });
            } catch (e1) {
                res = await fetch(`/api/v1/chatbot/status${suffix}`, { headers: getAuthHeaders() });
            }
            if (!res || !res.ok) return aiConnectionState;
            const payload = await res.json();
            const stObj = payload && (payload.ai_status || (payload.status ? payload : null));
            if (stObj) {
                aiConnectionState = Object.assign({}, aiConnectionState, stObj);
                renderAiConnectionPill();
                updateModeIndicators();
            }
        } catch (err) {
            // Non-blocking status check
        }
        return aiConnectionState;
    }

    function updateAiStatusFromChatResponse(data, httpStatus) {
        if (data && typeof data === 'object') {
            if (data.ai_status) {
                aiConnectionState.status = data.ai_status;
            }
            if (data.ai_status_label) {
                aiConnectionState.status_label = data.ai_status_label;
            }
            if (typeof data.ai_verified_reachable === 'boolean') {
                aiConnectionState.verified_reachable = data.ai_verified_reachable;
            }
            if (data.demo_mode || data.simulated) {
                aiConnectionState.demo_mode_active = true;
                aiConnectionState.status = 'demo_mode';
                aiConnectionState.verified_reachable = false;
            }
            if (data.success && data.response_source === 'openrouter_ai' && !data.simulated) {
                aiConnectionState.status = 'reachable';
                aiConnectionState.verified_reachable = true;
                aiConnectionState.configured = true;
                if (data.actual_model) {
                    aiConnectionState.last_working_model = data.actual_model;
                }
            } else if (!data.success) {
                const cat = data.error_category || '';
                if (cat === 'ai_not_configured') {
                    aiConnectionState.status = 'not_configured';
                    aiConnectionState.configured = false;
                    aiConnectionState.verified_reachable = false;
                } else if (cat === 'auth_error' || httpStatus === 502) {
                    aiConnectionState.status = 'auth_failed';
                    aiConnectionState.verified_reachable = false;
                } else if (cat === 'rate_limited' || httpStatus === 429) {
                    aiConnectionState.status = 'rate_limited';
                } else if (cat === 'model_not_found') {
                    aiConnectionState.status = 'model_unavailable';
                } else if (httpStatus >= 500) {
                    aiConnectionState.status = 'provider_unavailable';
                }
            }
        }
        renderAiConnectionPill();
        updateModeIndicators();
    }

    function updateModeIndicators() {
        const timeEl = el('bar-telemetry-time');
        const timeDivider = el('bar-time-divider');
        const modePill = el('chat-mode-pill');
        const chatArchSubtitle = el('chat-arch-subtitle');
        const barArchIndicator = el('bar-architecture-indicator');

        renderAiConnectionPill();

        if (chatMode === 'general') {
            const genArch = getAiArchitectureSummaryText(true);
            if (barArchIndicator) {
                barArchIndicator.innerHTML = `<span class="material-symbols-outlined text-[13px]">psychology</span> ${escapeHtml(genArch)}`;
                barArchIndicator.className = 'text-[11px] text-purple-300 flex items-center gap-1 font-semibold px-2 py-0.5 rounded bg-purple-950/60 border border-purple-700/60 shadow-xs';
            }
            if (timeEl) timeEl.classList.add('hidden');
            if (timeDivider) timeDivider.classList.add('hidden');
            if (modePill) {
                modePill.innerHTML = `<span class="material-symbols-outlined text-[12px]">psychology</span> General Chat`;
                modePill.className = 'px-2.5 py-0.5 rounded text-[10px] font-bold bg-purple-900/40 text-purple-300 border border-purple-700/60 flex items-center gap-1';
            }
            if (chatArchSubtitle) {
                chatArchSubtitle.textContent = genArch;
            }
        } else {
            const patArch = getAiArchitectureSummaryText(false);
            if (barArchIndicator) {
                barArchIndicator.innerHTML = `<span class="material-symbols-outlined text-[13px]">database</span> ${escapeHtml(patArch)}`;
                barArchIndicator.className = 'text-[11px] text-cyan-300 flex items-center gap-1 font-semibold px-2 py-0.5 rounded bg-slate-800/80 border border-slate-700/80 shadow-xs';
            }
            if (timeEl) {
                timeEl.classList.remove('hidden');
                if (!activePatientData) {
                    timeEl.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-emerald-400 live-pulse"></span><span class="material-symbols-outlined text-[13px]">schedule</span> Ready`;
                    timeEl.className = 'text-[11px] text-emerald-400 flex items-center gap-1 font-mono';
                }
            }
            if (timeDivider) timeDivider.classList.remove('hidden');
            if (modePill) {
                modePill.innerHTML = `<span class="material-symbols-outlined text-[12px]">account_circle</span> Patient Chat`;
                modePill.className = 'px-2.5 py-0.5 rounded text-[10px] font-bold bg-blue-900/60 text-cyan-300 border border-blue-700/60 flex items-center gap-1';
            }
            if (chatArchSubtitle) {
                chatArchSubtitle.textContent = patArch;
            }
        }
    }

    function applyDoctorWorkspaceLayoutForMode() {
        const summaryCol = el('left-dashboard-column');
        const splitDivider = el('split-panel-divider');
        const chatCol = el('right-chatbot-column');
        const mobileTabsBar = el('mobile-mode-tabs-bar');
        const welcomePicksBox = el('welcome-patient-picks-box');
        const welcomeDesc = el('welcome-description');
        const telemetrySimBtn = el('chat-telemetry-sim-btn');

        const patientOnlyBarIds = [
            'bar-patient-divider',
            'patient-selector-container',
            'bar-loc-divider',
            'bar-location-container',
            'bar-ews-divider',
            'bar-ews-container',
            'bar-time-divider',
            'bar-telemetry-time',
            'switch-patient-btn'
        ];

        if (chatMode === 'general') {
            closePatientDropdown();

            patientOnlyBarIds.forEach(id => {
                const node = el(id);
                if (node) node.classList.add('hidden');
            });

            if (mobileTabsBar) mobileTabsBar.classList.add('hidden');
            if (welcomePicksBox) welcomePicksBox.classList.add('hidden');
            if (telemetrySimBtn) telemetrySimBtn.classList.add('hidden');
            if (splitDivider) splitDivider.classList.add('lg:hidden');
            if (welcomeDesc) {
                welcomeDesc.textContent = 'Hello Clinician. Operating in General Chat (Standalone Medical Knowledge). Ask general medical, physiological, pharmacological, or clinical scoring questions. Patient EHR records and hospital protocols remain strictly isolated.';
            }

            if (summaryCol) {
                summaryCol.classList.add('hidden');
                summaryCol.classList.remove('flex', 'lg:flex');
            }
            if (chatCol) {
                chatCol.style.width = '';
                chatCol.style.flex = '';
                chatCol.classList.remove('hidden', 'lg:w-1/2', 'border-l', 'border-slate-800/90');
                chatCol.classList.add('flex', 'w-full', 'flex-1');
            }
        } else {
            patientOnlyBarIds.forEach(id => {
                const node = el(id);
                if (node) node.classList.remove('hidden');
            });

            if (mobileTabsBar) mobileTabsBar.classList.remove('hidden');
            if (welcomePicksBox) welcomePicksBox.classList.remove('hidden');
            if (telemetrySimBtn) telemetrySimBtn.classList.remove('hidden');
            if (splitDivider) splitDivider.classList.remove('lg:hidden');
            if (welcomeDesc) {
                welcomeDesc.textContent = 'Hello Clinician. I am Dr. Setu, your intelligent ICU ↔ HDU transfer decision assistant. I provide real-time patient handovers, vital telemetry trajectory analysis, explainable EWS risk scores, hospital SOP citations, and clinical image inspection.';
            }

            if (summaryCol) {
                summaryCol.classList.remove('hidden');
                summaryCol.classList.add('w-full', 'lg:w-1/2', 'flex');
            }
            if (chatCol) {
                chatCol.classList.remove('flex-1', 'flex');
                chatCol.classList.add('hidden', 'lg:flex', 'w-full', 'lg:w-1/2', 'border-l', 'border-slate-800/90');
            }

            if (window.innerWidth < 1024 && typeof window.switchMobileTab === 'function') {
                window.switchMobileTab('summary');
            }
        }
    }

    function setChatMode(newMode) {
        chatMode = newMode === 'general' ? 'general' : 'patient';
        activeChatImageContext = null;
        const patientBtn = el('mode-patient-btn');
        const generalBtn = el('mode-general-btn');
        const pDropdownBtn = el('patient-dropdown-btn');
        const pCodeEl = el('bar-patient-code');
        const locContainer = el('bar-location-container');
        const ewsContainer = el('bar-ews-container');
        const ewsDivider = el('bar-ews-divider');
        const syncBtn = el('sync-vitals-btn');
        const switchBtn = el('switch-patient-btn');
        const userInputEl = el('user-input');

        updateModeIndicators();
        applyDoctorWorkspaceLayoutForMode();

        if (chatMode === 'general') {
            if (patientBtn) patientBtn.className = 'px-2.5 py-1 text-xs font-semibold rounded-md flex items-center gap-1 transition-all text-slate-400 hover:text-slate-200 cursor-pointer';
            if (generalBtn) generalBtn.className = 'px-2.5 py-1 text-xs font-bold rounded-md flex items-center gap-1 transition-all bg-purple-600 text-white shadow-xs cursor-pointer';

            if (syncBtn) syncBtn.disabled = true;
            if (userInputEl) userInputEl.placeholder = 'Ask general medical, physiological, or scoring questions (LLM general knowledge only)...';

            const modeBannerDetail = getAiArchitectureSummaryText(true);
            appendMessage(
                'bot',
                `🌐 **Switched to General Healthcare Chat Mode.**\n\nMode status: **${escapeHtml(modeBannerDetail)}** (Zero Patient Data).\n\nYou can query general medical concepts, physiological mechanisms, pharmacology, diagnostic lab patterns, and clinical scoring definitions.\n\n*Privacy & Isolation: Individual patient records, telemetry, MySQL patient queries, and ChromaDB clinical protocols are strictly isolated from this mode.*`
            );
        } else {
            if (patientBtn) patientBtn.className = 'px-2.5 py-1 text-xs font-bold rounded-md flex items-center gap-1 transition-all bg-blue-600 text-white shadow-xs cursor-pointer';
            if (generalBtn) generalBtn.className = 'px-2.5 py-1 text-xs font-semibold rounded-md flex items-center gap-1 transition-all text-slate-400 hover:text-slate-200 cursor-pointer';

            if (pDropdownBtn) pDropdownBtn.className = 'bg-blue-900/60 hover:bg-blue-800/80 text-white font-bold text-xs px-2.5 py-1 rounded-lg border border-blue-600/50 flex items-center gap-1.5 transition-all shadow-xs focus:outline-none focus:ring-1 focus:ring-cyan-400 cursor-pointer';
            if (ewsContainer) ewsContainer.classList.remove('hidden');
            if (ewsDivider) ewsDivider.classList.remove('hidden');
            if (switchBtn) switchBtn.classList.remove('hidden');
            if (userInputEl) {
                userInputEl.placeholder = chatbotConfig.role === 'nurse'
                    ? 'Ask Dr. Setu about current vitals, EWS risk, nursing SOPs, or transfer readiness...'
                    : 'Ask Dr. Setu about current vitals, EWS risk, hospital protocols, or transfer decision...';
            }

            const authorizedMatch = activePatientData && Array.isArray(authorizedPatients)
                ? authorizedPatients.find(p => String(p.patient_id || p.id) === String(activePatientData.patient_id || activePatientData.id))
                : null;

            if (authorizedMatch) {
                selectPatient(authorizedMatch, false);
                appendMessage(
                    'bot',
                    `👤 **Switched to Patient Chat Mode.**\n\nActive context for **${escapeHtml(authorizedMatch.name || 'Selected Patient')}** (${escapeHtml(authorizedMatch.patient_code || '')}) restored from verified Jeevan Setu MySQL records + ChromaDB clinical protocols.`
                );
            } else if (authorizedPatients && authorizedPatients.length > 0) {
                selectPatient(authorizedPatients[0], false);
                appendMessage(
                    'bot',
                    `👤 **Switched to Patient Chat Mode.**\n\nActive context for **${escapeHtml(authorizedPatients[0].name)}** selected.`
                );
            } else {
                if (el('bar-patient-name')) el('bar-patient-name').textContent = 'Select a Patient';
                if (pCodeEl) pCodeEl.textContent = '--';
                if (locContainer) locContainer.innerHTML = 'Location: <strong class="text-white">--</strong>';
            }
        }
        renderQuickActions();
    }

    function sendGeneralQuickPrompt(promptText) {
        sendMessage(promptText);
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 7. PATIENT SELECTION & CONVERSATION HISTORY RESTORATION
    // ─────────────────────────────────────────────────────────────────────────
    async function loadConversationHistory(patientId) {
        if (!patientId) return;
        try {
            const res = await fetch(`/chatbot/history/${patientId}?limit=5`, { headers: getAuthHeaders() });
            if (!res.ok) return;
            const data = await res.json();
            if (data.success && Array.isArray(data.data) && data.data.length > 0) {
                return data.data;
            }
        } catch (e) {
            // Non-blocking history fetch
        }
        return [];
    }

    function selectPatient(patient, announceChat = true) {
        if (!patient) return;
        activeChatImageContext = null;
        const pid = patient.patient_id || patient.id;
        activePatientId = pid;
        activePatientData = patient;
        sessionStorage.setItem(chatbotConfig.storagePatientKey, pid);

        if (chatMode !== 'patient') {
            chatMode = 'patient';
            const patientBtn = el('mode-patient-btn');
            const generalBtn = el('mode-general-btn');
            if (patientBtn) patientBtn.className = 'px-2.5 py-1 text-xs font-bold rounded-md flex items-center gap-1 transition-all bg-blue-600 text-white shadow-xs cursor-pointer';
            if (generalBtn) generalBtn.className = 'px-2.5 py-1 text-xs font-semibold rounded-md flex items-center gap-1 transition-all text-slate-400 hover:text-slate-200 cursor-pointer';
            if (el('bar-ews-container')) el('bar-ews-container').classList.remove('hidden');
            if (el('bar-ews-divider')) el('bar-ews-divider').classList.remove('hidden');
            if (el('switch-patient-btn')) el('switch-patient-btn').classList.remove('hidden');
            updateModeIndicators();
            applyDoctorWorkspaceLayoutForMode();
            renderQuickActions();
        }

        if (el('bar-patient-name')) el('bar-patient-name').textContent = patient.name || `Patient #${pid}`;
        if (el('bar-patient-code')) el('bar-patient-code').textContent = patient.patient_code || `JS-${pid}`;

        const locContainer = el('bar-location-container');
        const wardName = patient.ward_type || patient.ward_name || 'ICU';
        const bedNumber = patient.bed_number || 'N/A';
        if (locContainer) {
            locContainer.innerHTML = `Location: <strong class="text-white" id="bar-patient-ward">${escapeHtml(wardName)}</strong> (Bed: <span id="bar-patient-bed">${escapeHtml(bedNumber)}</span>)`;
        }

        const ewsBadge = el('bar-patient-ews');
        const ewsVal = patient.ews_score ?? 0;
        const risk = (patient.ews_risk_level || patient.risk_level || (ewsVal >= 7 ? 'CRITICAL' : (ewsVal >= 5 ? 'HIGH' : (ewsVal >= 1 ? 'MEDIUM' : 'LOW')))).toUpperCase();
        if (ewsBadge) {
            ewsBadge.textContent = `${ewsVal} (${risk})`;
            if (risk === 'CRITICAL' || risk === 'HIGH' || ewsVal >= 5) {
                ewsBadge.className = 'px-2 py-0.5 rounded font-bold text-[11px] bg-red-600 text-white shadow-xs';
            } else if (risk === 'MEDIUM' || ewsVal >= 1) {
                ewsBadge.className = 'px-2 py-0.5 rounded font-bold text-[11px] bg-amber-500 text-white shadow-xs';
            } else {
                ewsBadge.className = 'px-2 py-0.5 rounded font-bold text-[11px] bg-emerald-600 text-white shadow-xs';
            }
        }

        const recTime = patient.recorded_at || patient.vitals_recorded_at || 'Recently recorded';
        if (el('bar-telemetry-time')) {
            el('bar-telemetry-time').innerHTML = `<span class="material-symbols-outlined text-[13px]">schedule</span> Recorded: ${escapeHtml(recTime)}`;
        }

        const syncVitalsBtn = el('sync-vitals-btn');
        if (syncVitalsBtn) syncVitalsBtn.disabled = false;

        closePatientDropdown();
        renderPatientDropdown(authorizedPatients);

        const searchInput = el('top-patient-search');
        if (searchInput) searchInput.value = patient.name || '';

        fetch(`/chatbot/patient/${pid}/summary`, { headers: getAuthHeaders() })
            .then(r => {
                if (r.status === 403) throw new Error('Unauthorized');
                return r.json();
            })
            .then(data => {
                if (data.success && data.context) {
                    activePatientData = data.context.patient || patient;
                    if (data.context.ews && ewsBadge) {
                        const e = data.context.ews;
                        const eScore = e.score ?? ewsVal;
                        const eRisk = (e.risk_level || risk).toUpperCase();
                        ewsBadge.textContent = `${eScore} (${eRisk})`;
                        if (eRisk === 'CRITICAL' || eRisk === 'HIGH' || eScore >= 5) {
                            ewsBadge.className = 'px-2 py-0.5 rounded font-bold text-[11px] bg-red-600 text-white shadow-xs';
                        } else if (eRisk === 'MEDIUM' || eScore >= 1) {
                            ewsBadge.className = 'px-2 py-0.5 rounded font-bold text-[11px] bg-amber-500 text-white shadow-xs';
                        } else {
                            ewsBadge.className = 'px-2 py-0.5 rounded font-bold text-[11px] bg-emerald-600 text-white shadow-xs';
                        }
                    }
                    if (data.context && typeof window.updateDashboardFromContext === 'function') {
                        window.updateDashboardFromContext(data.context, data.text);
                    }
                    if (announceChat) {
                        const roundLabel = chatbotConfig.role === 'nurse' ? 'nurse rounds' : 'clinical rounds';
                        appendMessage(
                            'bot',
                            `Patient **${escapeHtml(patient.name)}** (${escapeHtml(patient.patient_code || 'JS-' + pid)}) selected for ${roundLabel}.\n\n**Location:** ${escapeHtml(patient.ward_type || 'ICU')} (Bed ${escapeHtml(patient.bed_number || 'N/A')}) | **EWS:** ${patient.ews_score ?? 0} (${escapeHtml(risk)})\n**Diagnosis:** ${escapeHtml(data.context.diagnosis || patient.diagnosis || 'Documented in EHR')}\n\nYou can ask clinical questions, compare with hospital protocols, upload clinical images, or check transfer status for this patient.`
                        );
                    }
                }
            })
            .catch(() => {
                if (announceChat) {
                    appendMessage('bot', `Patient **${escapeHtml(patient.name)}** (${escapeHtml(patient.patient_code || 'JS-' + pid)}) selected.`);
                }
            });
    }

    function selectPatientById(pid) {
        const patient = authorizedPatients.find(p => String(p.patient_id || p.id) === String(pid));
        if (patient) {
            selectPatient(patient, true);
        } else {
            appendMessage('bot', '⚠️ **Access Forbidden**: Patient #' + pid + ' is not assigned to your clinician account.');
        }
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 8. CORE MESSAGE SENDING (with Duplicate-Submission Lock & Error Handling)
    // ─────────────────────────────────────────────────────────────────────────
    function setSendingState(sending) {
        isSending = sending;
        const sendBtn = el('send-btn');
        const userInput = el('user-input');
        const typingIndicator = el('typing-indicator');
        if (sendBtn) {
            sendBtn.disabled = sending;
            if (sending) {
                sendBtn.classList.add('opacity-60', 'cursor-not-allowed');
            } else {
                sendBtn.classList.remove('opacity-60', 'cursor-not-allowed');
            }
        }
        if (userInput) {
            userInput.disabled = sending;
        }
        if (typingIndicator) {
            if (sending) {
                typingIndicator.classList.remove('hidden');
            } else {
                typingIndicator.classList.add('hidden');
            }
        }
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 8. ATTACHMENT STAGING & PREVIEW (Composer Upgrade)
    // ─────────────────────────────────────────────────────────────────────────
    function stageChatAttachment(file) {
        if (!file) return;

        const allowedTypes = ['image/png', 'image/jpeg', 'image/webp'];
        if (!allowedTypes.includes(file.type)) {
            appendMessage('bot', '⚠️ **Unsupported Image Format**: Only `PNG`, `JPEG`, and `WebP` images are supported.');
            return;
        }

        const maxBytes = 10 * 1024 * 1024; // 10 MB
        if (file.size > maxBytes) {
            appendMessage('bot', '⚠️ **File Too Large**: Maximum allowed image size is **10 MB**.');
            return;
        }

        if (stagedImagePreviewUrl) {
            try { URL.revokeObjectURL(stagedImagePreviewUrl); } catch (e) { }
        }

        stagedImageFile = file;
        stagedImagePreviewUrl = URL.createObjectURL(file);

        const container = el('chat-attachment-preview-container');
        const thumb = el('chat-attachment-thumbnail');
        const fallbackIcon = el('chat-attachment-fallback-icon');
        const nameEl = el('chat-attachment-filename');
        const sizeEl = el('chat-attachment-filesize');

        if (thumb) {
            thumb.src = stagedImagePreviewUrl;
            thumb.classList.remove('hidden');
        }
        if (fallbackIcon) fallbackIcon.classList.add('hidden');
        if (nameEl) nameEl.textContent = file.name || 'Attached Image';
        if (sizeEl) sizeEl.textContent = formatFileSize(file.size);
        if (container) container.classList.remove('hidden');
    }

    function removeChatAttachment() {
        if (stagedImagePreviewUrl) {
            try { URL.revokeObjectURL(stagedImagePreviewUrl); } catch (e) { }
            stagedImagePreviewUrl = null;
        }
        stagedImageFile = null;

        const container = el('chat-attachment-preview-container');
        const thumb = el('chat-attachment-thumbnail');
        const fallbackIcon = el('chat-attachment-fallback-icon');
        const input = el('chat-image-upload-input');

        if (container) container.classList.add('hidden');
        if (thumb) {
            thumb.src = '';
            thumb.classList.add('hidden');
        }
        if (fallbackIcon) fallbackIcon.classList.remove('hidden');
        if (input) input.value = '';
    }

    function triggerPatientImageUpload() {
        const fileInput = el('chat-image-upload-input');
        if (fileInput) {
            fileInput.value = '';
            fileInput.click();
        }
    }

    function handlePatientImageSelected(event) {
        const fileInput = event.target;
        if (!fileInput || !fileInput.files || fileInput.files.length === 0) return;
        const file = fileInput.files[0];
        stageChatAttachment(file);
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 9. CORE MESSAGE SENDING (Supports Text-Only, Image-Only, and Combined)
    // ─────────────────────────────────────────────────────────────────────────
    async function sendMessage(msgText, customVitals = null, customNotes = null) {
        if (isSending) return;
        const cleanMsg = (msgText || '').trim();
        const hasAttachment = Boolean(stagedImageFile);

        if (!cleanMsg && !customVitals && !hasAttachment) return;

        // In patient mode, if sending image ensure active patient is selected
        if (hasAttachment && chatMode === 'patient' && !activePatientId) {
            appendMessage('bot', '⚠️ **No Patient Selected**: Please select an authorized patient from the dropdown before uploading a clinical image.');
            return;
        }

        const displayText = cleanMsg || (customVitals
            ? `Evaluate Custom Telemetry (HR: ${customVitals.heart_rate || 'N/A'} bpm, RR: ${customVitals.respiratory_rate || 'N/A'}/min, BP: ${customVitals.blood_pressure_sys || 'N/A'}/${customVitals.blood_pressure_dia || 'N/A'}, Temp: ${customVitals.temperature || 'N/A'}°C)`
            : (hasAttachment ? `📎 Attached Image: ${stagedImageFile.name}` : ''));

        const userMsgData = hasAttachment ? {
            imagePreviewUrl: stagedImagePreviewUrl,
            imageName: stagedImageFile.name,
            imageSize: formatFileSize(stagedImageFile.size)
        } : null;

        appendMessage('user', displayText, userMsgData);

        const userInput = el('user-input');
        if (userInput) userInput.value = '';
        setSendingState(true);

        const sendingFile = stagedImageFile;
        const sendingPreviewUrl = stagedImagePreviewUrl;

        try {
            let response;
            let data;

            if (sendingFile) {
                // Submit multimodal payload via FormData
                const formData = new FormData();
                formData.append('image', sendingFile);
                formData.append('mode', chatMode);
                if (chatMode === 'patient' && activePatientId) {
                    formData.append('patient_id', String(activePatientId));
                }
                formData.append('title', sendingFile.name);
                formData.append('image_type', 'other');
                if (cleanMsg) {
                    formData.append('message', cleanMsg);
                }

                try {
                    response = await fetch('/chatbot/image/upload', {
                        method: 'POST',
                        headers: getAuthHeaders(false),
                        body: formData
                    });
                } catch (e1) {
                    response = await fetch('/api/v1/chatbot/image/upload', {
                        method: 'POST',
                        headers: getAuthHeaders(false),
                        body: formData
                    });
                }

                data = await response.json().catch(() => ({}));
            } else {
                // Standard text / telemetry payload
                const payload = {
                    message: cleanMsg,
                    mode: chatMode,
                    patient_id: chatMode === 'patient' ? activePatientId : null,
                    conversation_id: activeConversationId,
                    conversation_history: getScopedConversationHistory()
                };
                if (activeChatImageContext && activeChatImageContext.imageId) {
                    payload.active_image_id = activeChatImageContext.imageId;
                }
                if (customVitals) payload.custom_vitals = customVitals;
                if (customNotes) payload.custom_notes = customNotes;

                const chatController = typeof AbortController !== 'undefined' ? new AbortController() : null;
                const chatTimeoutId = chatController ? setTimeout(() => chatController.abort(), 45000) : null;
                try {
                    try {
                        response = await fetch('/chatbot/message', {
                            method: 'POST',
                            headers: getAuthHeaders(true),
                            credentials: 'same-origin',
                            body: JSON.stringify(payload),
                            signal: chatController ? chatController.signal : undefined
                        });
                    } catch (e1) {
                        if (e1 && e1.name === 'AbortError') throw e1;
                        response = await fetch('/api/v1/chatbot/message', {
                            method: 'POST',
                            headers: getAuthHeaders(true),
                            credentials: 'same-origin',
                            body: JSON.stringify(payload),
                            signal: chatController ? chatController.signal : undefined
                        });
                    }
                } finally {
                    if (chatTimeoutId) clearTimeout(chatTimeoutId);
                }

                data = await response.json().catch(() => ({}));
            }

            setSendingState(false);
            if (userInput) userInput.focus();

            updateAiStatusFromChatResponse(data, response.status);

            if (response.status === 401) {
                appendMessage('bot', '🔒 **Session Expired or Unauthenticated (401)**: Please sign in again to continue using the Jeevan Setu Clinical Assistant.', {
                    is_error: true,
                    error_category: 'session_unauthenticated',
                    can_retry: false
                });
                return;
            }

            if (response.status === 403) {
                appendMessage('bot', `⚠️ **Access Forbidden (403)**: ${data.error || 'You are not authorized to perform this clinical action under hospital RBAC policy.'}`, {
                    is_error: true,
                    error_category: 'rbac_forbidden',
                    can_retry: false
                });
                return;
            }

            if (response.status === 404 && (!data || data.error_category !== 'model_not_found')) {
                appendMessage('bot', '⚠️ **Patient Record Not Found (404)**: The requested patient record could not be located in Jeevan Setu.', {
                    is_error: true,
                    error_category: 'patient_not_found',
                    can_retry: false
                });
                return;
            }

            if (response.status === 429) {
                lastFailedRequest = { message: cleanMsg, customVitals, customNotes };
                if (userInput && !userInput.value && cleanMsg) userInput.value = cleanMsg;
                const busyMsg = (data && (data.error || data.text))
                    ? (data.error || data.text)
                    : '⏳ The AI service is temporarily busy due to rate limits. Please retry shortly.';
                appendMessage('bot', busyMsg, {
                    is_error: true,
                    error_category: (data && data.error_category) || 'rate_limited',
                    requested_model: data && data.requested_model,
                    http_status: (data && data.http_status) || 429,
                    provider_name: data && data.provider_name,
                    limit_source: data && data.limit_source,
                    retry_after: data && data.retry_after,
                    can_retry: true
                });
                return;
            }

            if (data && data.success) {
                lastFailedRequest = null;
                // Remove staged attachment only on confirmed successful send
                if (sendingFile) {
                    removeChatAttachment();
                    if (data.image) {
                        activeChatImageContext = {
                            imageId: data.image.image_id || data.image.patient_image_id,
                            title: data.image.title,
                            url: data.image.image_url
                        };
                    }
                }

                if (chatMode === 'patient' && data.patient_id && (!activePatientId || String(activePatientId) !== String(data.patient_id))) {
                    const authP = authorizedPatients.find(p => String(p.patient_id || p.id) === String(data.patient_id));
                    if (authP) {
                        selectPatient(authP, false);
                    }
                }
                const replyText = data.text || data.response || '';
                if (cleanMsg && replyText && !sendingFile) {
                    pushScopedConversationTurn(cleanMsg, replyText);
                }
                appendMessage('bot', replyText, data);
            } else {
                // Preserve image & typed question so clinician does not lose context on retry
                lastFailedRequest = { message: cleanMsg, customVitals, customNotes };
                if (sendingFile && data && data.image && data.image_saved) {
                    removeChatAttachment();
                    activeChatImageContext = {
                        imageId: data.image.image_id || data.image.patient_image_id,
                        title: data.image.title,
                        url: data.image.image_url
                    };
                }
                if (userInput && !userInput.value && cleanMsg) {
                    userInput.value = cleanMsg;
                }
                appendMessage(
                    'bot',
                    (data && (data.error || data.text)) || 'Dr. Setu AI could not complete your request right now. Please check AI provider configuration or retry.',
                    {
                        is_error: true,
                        error_category: (data && data.error_category) || 'provider_unavailable',
                        requested_model: data && data.requested_model,
                        http_status: (data && data.http_status) || (response && !response.ok ? response.status : null),
                        provider_name: data && data.provider_name,
                        limit_source: data && data.limit_source,
                        retry_after: data && data.retry_after,
                        can_retry: true
                    }
                );
            }
        } catch (err) {
            setSendingState(false);
            lastFailedRequest = { message: cleanMsg, customVitals, customNotes };
            if (userInput) {
                if (!userInput.value && cleanMsg) userInput.value = cleanMsg;
                userInput.focus();
            }
            const isTimeoutErr = err && err.name === 'AbortError';
            // Retain staged attachment on network/timeout failure
            appendMessage(
                'bot',
                isTimeoutErr
                    ? '⏱️ **AI Request Timed Out**: The AI service did not respond within 45 seconds. Your question was preserved — please retry shortly.'
                    : '⚠️ **Network Connection Error**: Unable to reach the Jeevan Setu chatbot service. Please verify your connection and retry.',
                {
                    is_error: true,
                    error_category: isTimeoutErr ? 'timeout' : 'network_error',
                    can_retry: true
                }
            );
        }
    }

    function retryLastChatRequest() {
        if (isSending) return;
        const userInput = el('user-input');
        if (lastFailedRequest && (lastFailedRequest.message || lastFailedRequest.customVitals || stagedImageFile)) {
            const req = lastFailedRequest;
            sendMessage(req.message || (userInput ? userInput.value : ''), req.customVitals || null, req.customNotes || null);
        } else if (userInput && userInput.value.trim()) {
            sendMessage(userInput.value.trim());
        }
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 10. CUSTOM TELEMETRY SIMULATOR MODAL & QUICK ACTIONS
    // ─────────────────────────────────────────────────────────────────────────
    function openCustomTelemetryModal() {
        const modal = el('custom-telemetry-modal');
        if (modal) modal.classList.remove('hidden');
    }

    function closeCustomTelemetryModal() {
        const modal = el('custom-telemetry-modal');
        if (modal) modal.classList.add('hidden');
    }

    function resetCustomTelemetryForm() {
        if (el('custom-hr')) el('custom-hr').value = '';
        if (el('custom-rr')) el('custom-rr').value = '';
        if (el('custom-sys')) el('custom-sys').value = '';
        if (el('custom-dia')) el('custom-dia').value = '';
        if (el('custom-temp')) el('custom-temp').value = '';
        if (el('custom-avpu')) el('custom-avpu').value = 'Alert';
        if (el('custom-notes')) el('custom-notes').value = '';
    }

    function loadTelemetryPreset(type) {
        if (type === 'sepsis') {
            el('custom-hr').value = 128;
            el('custom-rr').value = 28;
            el('custom-sys').value = 85;
            el('custom-dia').value = 52;
            el('custom-temp').value = 39.2;
            el('custom-avpu').value = 'Voice';
            el('custom-notes').value = 'Suspected septic shock with severe physiological decompensation.';
        } else if (type === 'resp_distress') {
            el('custom-hr').value = 118;
            el('custom-rr').value = 32;
            el('custom-sys').value = 135;
            el('custom-dia').value = 88;
            el('custom-temp').value = 37.8;
            el('custom-avpu').value = 'Alert';
            el('custom-notes').value = 'Acute respiratory distress with severe tachypnea and tachycardia.';
        } else if (type === 'tachycardia') {
            el('custom-hr').value = 142;
            el('custom-rr').value = 24;
            el('custom-sys').value = 88;
            el('custom-dia').value = 56;
            el('custom-temp').value = 38.1;
            el('custom-avpu').value = 'Voice';
            el('custom-notes').value = 'Hemodynamically unstable supraventricular tachycardia with borderline hypotension.';
        } else if (type === 'normal') {
            el('custom-hr').value = 74;
            el('custom-rr').value = 16;
            el('custom-sys').value = 120;
            el('custom-dia').value = 80;
            el('custom-temp').value = 36.8;
            el('custom-avpu').value = 'Alert';
            el('custom-notes').value = 'Normal baseline telemetry parameters.';
        }
    }

    function submitCustomTelemetry() {
        const vitals = {};
        const hr = parseFloat(el('custom-hr')?.value);
        const rr = parseFloat(el('custom-rr')?.value);
        const sys = parseFloat(el('custom-sys')?.value);
        const dia = parseFloat(el('custom-dia')?.value);
        const temp = parseFloat(el('custom-temp')?.value);
        const avpu = el('custom-avpu')?.value;
        const notes = (el('custom-notes')?.value || '').trim();

        if (!isNaN(hr)) vitals.heart_rate = hr;
        if (!isNaN(rr)) vitals.respiratory_rate = rr;
        if (!isNaN(sys)) vitals.blood_pressure_sys = sys;
        if (!isNaN(dia)) vitals.blood_pressure_dia = dia;
        if (!isNaN(temp)) vitals.temperature = temp;
        if (avpu) vitals.consciousness = avpu;

        if (Object.keys(vitals).length === 0 && !notes) {
            alert('Please enter at least one vital parameter or clinical note.');
            return;
        }

        closeCustomTelemetryModal();
        const queryText = notes || `Assess custom telemetry: HR ${vitals.heart_rate || 'N/A'} bpm, BP ${vitals.blood_pressure_sys || 'N/A'}/${vitals.blood_pressure_dia || 'N/A'} mmHg, RR ${vitals.respiratory_rate || 'N/A'}/min, Temp ${vitals.temperature || 'N/A'}°C`;
        sendMessage(queryText, vitals, notes);
    }

    async function syncLiveVitals() {
        if (!activePatientId || chatMode !== 'patient' || isSending) return;
        const typingIndicator = el('typing-indicator');
        if (typingIndicator) typingIndicator.classList.remove('hidden');
        try {
            const res = await fetch(`/chatbot/patient/${activePatientId}/summary`, { headers: getAuthHeaders() });
            const data = await res.json();
            if (typingIndicator) typingIndicator.classList.add('hidden');
            if (data.success) {
                selectPatient(data.context.patient || activePatientData, false);
                appendMessage('bot', `**Live Telemetry Update Synced** at ${new Date().toLocaleTimeString()}:\n\n` + data.text);
            }
        } catch (e) {
            if (typingIndicator) typingIndicator.classList.add('hidden');
        }
    }

    function sendQuickAction(actionName) {
        if (chatMode !== 'patient') {
            setChatMode('patient');
        }
        if (!activePatientId && actionName !== 'Patient Summary') {
            const roleTitle = chatbotConfig.role === 'nurse' ? 'Nurse' : 'Clinician';
            appendMessage('bot', `${roleTitle}, please select an authorized patient from the dropdown first before requesting ${actionName}.`);
            return;
        }
        if (actionName === 'Current Vitals') {
            sendMessage('What are the latest vitals?');
        } else if (actionName === 'Patient Summary') {
            sendMessage('Show complete patient summary');
        } else if (actionName === 'Vital Trends') {
            sendMessage('How have the vitals changed? Show vital trends.');
        } else if (actionName === 'EWS & Score') {
            sendMessage('What is the current EWS score and stability index?');
        } else if (actionName === 'Transfer Recommendation') {
            sendMessage('What is the transfer recommendation for this patient and why?');
        } else if (actionName === 'Protocol Comparison') {
            const q = chatbotConfig.role === 'nurse'
                ? 'Compare this patient current vitals and EWS with the hospital nursing escalation protocol and SOP.'
                : 'Compare this patient current vitals, EWS, and transfer status with the hospital ICU to HDU step-down protocol.';
            sendMessage(q);
        } else if (actionName === 'Previous Decisions') {
            sendMessage('Show transfer decision history and clinician reviews.');
        } else if (actionName === 'Documented Condition') {
            sendMessage('What illness or diagnosis is documented for this patient?');
        }
    }

    function confirmShowSummary(patientId) {
        const authP = authorizedPatients.find(p => String(p.patient_id || p.id) === String(patientId));
        if (!authP) {
            appendMessage('bot', '⚠️ **Access Forbidden**: You are not authorized to view clinical data for patient #' + patientId + '.');
            return;
        }
        selectPatient(authP, false);
        sendMessage('Show complete patient summary');
    }

    // ─────────────────────────────────────────────────────────────────────────
    // 11. INITIALIZATION & EVENT BINDINGS
    // ─────────────────────────────────────────────────────────────────────────
    function initJeevanSetuRagChatbot(options = {}) {
        chatbotConfig.role = (options.role || 'doctor').toLowerCase();
        chatbotConfig.storagePatientKey = chatbotConfig.role === 'nurse'
            ? 'jeevan_setu_nurse_active_patient_id'
            : 'jeevan_setu_active_patient_id';

        const chatForm = el('chat-form');
        const userInput = el('user-input');
        const dropdownSearch = el('dropdown-patient-search');
        const searchInput = el('top-patient-search');
        const searchDropdown = el('search-dropdown');
        const clearSearchBtn = el('clear-search-btn');
        const imageInput = el('chat-image-upload-input');

        if (chatForm) {
            chatForm.addEventListener('submit', (e) => {
                e.preventDefault();
                if (userInput) sendMessage(userInput.value);
            });
        }

        if (imageInput) {
            imageInput.addEventListener('change', handlePatientImageSelected);
        }

        if (dropdownSearch) {
            dropdownSearch.addEventListener('input', () => {
                const q = dropdownSearch.value.trim().toLowerCase();
                if (!q) {
                    renderPatientDropdown(authorizedPatients);
                    return;
                }
                const filtered = authorizedPatients.filter(p => {
                    const name = (p.name || '').toLowerCase();
                    const code = (p.patient_code || '').toLowerCase();
                    const ward = (p.ward_type || p.ward_name || '').toLowerCase();
                    const bed = (p.bed_number || '').toLowerCase();
                    return name.includes(q) || code.includes(q) || ward.includes(q) || bed.includes(q);
                });
                renderPatientDropdown(filtered);
            });
        }

        if (searchInput) {
            searchInput.addEventListener('input', () => {
                const q = searchInput.value.trim();
                if (q.length > 0) {
                    if (clearSearchBtn) clearSearchBtn.classList.remove('hidden');
                } else {
                    if (clearSearchBtn) clearSearchBtn.classList.add('hidden');
                    if (searchDropdown) searchDropdown.classList.add('hidden');
                    return;
                }

                clearTimeout(debounceTimer);
                debounceTimer = setTimeout(async () => {
                    try {
                        const res = await fetch(`/chatbot/patients/search?q=${encodeURIComponent(q)}`, { headers: getAuthHeaders() });
                        const data = await res.json();
                        if (data.success && Array.isArray(data.patients) && data.patients.length > 0) {
                            let html = '';
                            data.patients.forEach(p => {
                                const pid = p.patient_id || p.id;
                                html += `
                                    <div onclick="selectPatientById(${pid})"
                                         class="px-3.5 py-2.5 hover:bg-blue-50 cursor-pointer border-b border-gray-100 flex items-center justify-between transition-colors">
                                        <div>
                                            <p class="text-xs font-bold text-slate-800">${escapeHtml(p.name)}</p>
                                            <p class="text-[10px] text-slate-500">${p.age || '--'}y (${p.gender || '--'}) • <strong>${escapeHtml(p.ward_type || 'ICU')}</strong> (Bed ${escapeHtml(p.bed_number || 'N/A')})</p>
                                        </div>
                                        <span class="text-[10px] font-mono bg-blue-100 text-blue-800 font-bold px-2 py-0.5 rounded">${escapeHtml(p.patient_code || 'JS-' + pid)}</span>
                                    </div>
                                `;
                            });
                            if (searchDropdown) {
                                searchDropdown.innerHTML = html;
                                searchDropdown.classList.remove('hidden');
                            }
                        } else if (searchDropdown) {
                            const emptyMsg = chatbotConfig.role === 'nurse'
                                ? 'No matching assigned patients found.'
                                : 'No matching authorized patients found.';
                            searchDropdown.innerHTML = `<div class="p-3 text-xs text-gray-400">${emptyMsg}</div>`;
                            searchDropdown.classList.remove('hidden');
                        }
                    } catch (e) {
                        console.error('Search failed', e);
                    }
                }, 200);
            });
        }

        if (clearSearchBtn) {
            clearSearchBtn.addEventListener('click', () => {
                if (searchInput) searchInput.value = '';
                clearSearchBtn.classList.add('hidden');
                if (searchDropdown) searchDropdown.classList.add('hidden');
            });
        }

        document.addEventListener('click', (e) => {
            if (searchInput && searchDropdown && !searchInput.contains(e.target) && !searchDropdown.contains(e.target)) {
                searchDropdown.classList.add('hidden');
            }
            const dropdownMenu = el('patient-dropdown-menu');
            const pBtn = el('patient-dropdown-btn');
            const swBtn = el('switch-patient-btn');
            if (dropdownMenu && !dropdownMenu.contains(e.target) && (!pBtn || !pBtn.contains(e.target)) && (!swBtn || !swBtn.contains(e.target))) {
                closePatientDropdown();
            }
        });

        // Populate clinician profile in sidebar/header
        try {
            const userObj = JSON.parse(localStorage.getItem('jeevan_setu_user') || sessionStorage.getItem('jeevan_setu_user') || '{}');
            if (userObj && (userObj.full_name || userObj.username)) {
                const fullName = userObj.full_name || userObj.username;
                if (el('sidebar-clinician-name')) el('sidebar-clinician-name').textContent = fullName;
                if (el('sidebar-clinician-role')) {
                    const r = (userObj.role || chatbotConfig.role).toUpperCase();
                    el('sidebar-clinician-role').textContent = `${r} • Hospital Duty`;
                }
                if (el('sidebar-clinician-avatar')) {
                    el('sidebar-clinician-avatar').textContent = fullName.substring(0, 2).toUpperCase();
                }
                if (el('header-nurse-name')) el('header-nurse-name').textContent = fullName;
                if (el('header-nurse-ward')) el('header-nurse-ward').textContent = userObj.ward || userObj.department || 'Nurse Station';
            }
        } catch (e) { }

        // ─────────────────────────────────────────────────────────────────────
        // Clipboard Paste Listener (Ctrl+V): Handles image paste, preserves text paste
        // ─────────────────────────────────────────────────────────────────────
        document.addEventListener('paste', (e) => {
            const clipboardData = e.clipboardData || window.clipboardData;
            if (!clipboardData) return;

            const items = clipboardData.items;
            if (!items) return;

            for (let i = 0; i < items.length; i++) {
                const item = items[i];
                if (item.kind === 'file' && item.type.startsWith('image/')) {
                    e.preventDefault();
                    const blob = item.getAsFile();
                    if (blob) {
                        const ext = blob.type.split('/')[1] || 'png';
                        const timeStr = new Date().toISOString().replace(/[:.]/g, '-');
                        const file = new File([blob], `pasted_clip_${timeStr}.${ext}`, { type: blob.type });
                        stageChatAttachment(file);
                    }
                    return;
                }
            }
            // If clipboard contains plain text, browser default paste into user-input operates unhindered
        });

        // ─────────────────────────────────────────────────────────────────────
        // Drag and Drop Listeners: Interactive drop zone with visual indicators
        // ─────────────────────────────────────────────────────────────────────
        const chatFormEl = el('chat-form');
        const chatMessagesEl = el('chat-messages');
        const dropTargetNodes = [chatFormEl, chatMessagesEl].filter(Boolean);

        function onDragHighlight(e) {
            e.preventDefault();
            e.stopPropagation();
            if (chatFormEl) {
                chatFormEl.classList.add('ring-2', 'ring-blue-500', 'bg-blue-50/50');
            }
        }

        function onDragUnhighlight(e) {
            e.preventDefault();
            e.stopPropagation();
            if (chatFormEl && (!e.relatedTarget || !chatFormEl.contains(e.relatedTarget))) {
                chatFormEl.classList.remove('ring-2', 'ring-blue-500', 'bg-blue-50/50');
            }
        }

        function onFileDrop(e) {
            e.preventDefault();
            e.stopPropagation();
            if (chatFormEl) {
                chatFormEl.classList.remove('ring-2', 'ring-blue-500', 'bg-blue-50/50');
            }
            const dt = e.dataTransfer;
            if (dt && dt.files && dt.files.length > 0) {
                for (let i = 0; i < dt.files.length; i++) {
                    const f = dt.files[i];
                    if (f.type.startsWith('image/')) {
                        stageChatAttachment(f);
                        break;
                    }
                }
            }
        }

        // Prevent browser default window drag/drop behavior (which navigates away from page)
        window.addEventListener('dragover', (e) => e.preventDefault(), false);
        window.addEventListener('drop', (e) => e.preventDefault(), false);

        dropTargetNodes.forEach(node => {
            node.addEventListener('dragenter', onDragHighlight, false);
            node.addEventListener('dragover', (e) => { e.preventDefault(); e.stopPropagation(); }, false);
            node.addEventListener('dragleave', onDragUnhighlight, false);
            node.addEventListener('drop', onFileDrop, false);
        });

        const initialUrlMode = (new URLSearchParams(window.location.search).get('mode') || '').toLowerCase();
        if (initialUrlMode === 'general') {
            setChatMode('general');
        }
        loadAuthorizedPatients();
        renderQuickActions();
        updateModeIndicators();
        fetchAiConnectionStatus(false);
    }

    // Expose public functions to window for HTML onclick handlers
    window.fetchAiConnectionStatus = fetchAiConnectionStatus;
    window.getAiConnectionState = () => Object.assign({}, aiConnectionState);
    window.retryLastChatRequest = retryLastChatRequest;
    window.togglePatientDropdown = togglePatientDropdown;
    window.openPatientDropdown = openPatientDropdown;
    window.closePatientDropdown = closePatientDropdown;
    window.toggleSpeechReadout = toggleSpeechReadout;
    window.speakText = speakText;
    window.appendMessage = appendMessage;
    window.loadAuthorizedPatients = loadAuthorizedPatients;
    window.renderPatientDropdown = renderPatientDropdown;
    window.renderQuickActions = renderQuickActions;
    window.setChatMode = setChatMode;
    window.getCurrentChatMode = () => chatMode;
    window.sendGeneralQuickPrompt = sendGeneralQuickPrompt;
    window.selectPatient = selectPatient;
    window.selectPatientById = selectPatientById;
    window.sendMessage = sendMessage;
    window.stageChatAttachment = stageChatAttachment;
    window.removeChatAttachment = removeChatAttachment;
    window.triggerPatientImageUpload = triggerPatientImageUpload;
    window.handlePatientImageSelected = handlePatientImageSelected;
    window.openCustomTelemetryModal = openCustomTelemetryModal;
    window.closeCustomTelemetryModal = closeCustomTelemetryModal;
    window.resetCustomTelemetryForm = resetCustomTelemetryForm;
    window.loadTelemetryPreset = loadTelemetryPreset;
    window.submitCustomTelemetry = submitCustomTelemetry;
    window.syncLiveVitals = syncLiveVitals;
    window.sendQuickAction = sendQuickAction;
    window.confirmShowSummary = confirmShowSummary;
    async function startNewChat() {
        if (isStartingNewChat || isSending) return;
        isStartingNewChat = true;

        const newChatBtn = el('new-chat-btn');
        const originalHtml = newChatBtn ? newChatBtn.innerHTML : '';
        if (newChatBtn) {
            newChatBtn.disabled = true;
            newChatBtn.innerHTML = `<span class="material-symbols-outlined text-[13px] animate-spin">sync</span><span>Starting...</span>`;
        }

        try {
            // Reset only current active thread state (never deletes saved DB conversations or patient data)
            const scopeKey = getHistoryScopeKey();
            clientConversationHistory[scopeKey] = [];
            activeChatImageContext = null;
            lastFailedRequest = null;
            if (typeof removeChatAttachment === 'function') {
                removeChatAttachment();
            }

            let newConvId = null;
            const reqBody = {
                mode: chatMode,
                patient_id: chatMode === 'patient' ? activePatientId : null
            };
            try {
                let res = await fetch('/chatbot/new-chat', {
                    method: 'POST',
                    headers: getAuthHeaders(true),
                    body: JSON.stringify(reqBody)
                });
                if (!res.ok && res.status === 404) {
                    res = await fetch('/api/v1/chatbot/new-chat', {
                        method: 'POST',
                        headers: getAuthHeaders(true),
                        body: JSON.stringify(reqBody)
                    });
                }
                const json = await res.json().catch(() => ({}));
                if (res.ok && json.conversation_id) {
                    newConvId = json.conversation_id;
                }
            } catch (e) {
                // Fallback to client-generated thread ID if network is temporarily unavailable
            }

            activeConversationId = newConvId || generateClientConversationId();

            const chatBox = el('chat-messages');
            if (chatBox) {
                chatBox.innerHTML = '';
            }

            if (chatMode === 'general') {
                appendMessage(
                    'bot',
                    `✨ **Started New General Chat Thread.**\n\nPrevious conversation context has been cleared. Ask any general medical, physiological, pharmacological, or clinical scoring question (patient EHR records remain strictly isolated).`
                );
            } else if (activePatientData) {
                const pName = escapeHtml(activePatientData.name || 'Selected Patient');
                const pCode = escapeHtml(activePatientData.patient_code || '');
                appendMessage(
                    'bot',
                    `✨ **Started New Patient Chat Thread** for **${pName}**${pCode ? ` (${pCode})` : ''}.\n\nPrevious conversation messages have been cleared while keeping this patient's verified clinical context active.`
                );
            } else {
                appendMessage(
                    'bot',
                    `✨ **Started New Patient Chat Thread.**\n\nSelect a patient from the selector above to begin a fresh clinical handover conversation.`
                );
            }

            const userInputEl = el('user-input');
            if (userInputEl) userInputEl.focus();
        } finally {
            isStartingNewChat = false;
            if (newChatBtn) {
                newChatBtn.disabled = false;
                newChatBtn.innerHTML = originalHtml || `<span class="material-symbols-outlined text-[13px]">add_comment</span><span>New Chat</span>`;
            }
        }
    }

    window.startNewChat = startNewChat;
    window.getActiveConversationId = () => activeConversationId;
    window.loadConversationHistory = loadConversationHistory;
    window.initJeevanSetuRagChatbot = initJeevanSetuRagChatbot;

})(window);

