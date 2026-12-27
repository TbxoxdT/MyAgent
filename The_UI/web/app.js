/* ===== 网页版前端逻辑 =====
   和原来 Gradio 版做的事一样: 发消息、显示进度、打字机、思考折叠、
   左侧信息(余额/记忆/上次消耗)、上传文件、空闲自动发话(由后端通过 SSE 推送)
*/

"use strict";

const chatEl = document.getElementById("chat");
const msgInput = document.getElementById("msg-input");
const sendBtn = document.getElementById("send-btn");
const uploadBtn = document.getElementById("upload-btn");
const uploadList = document.getElementById("upload-list");
const refreshBtn = document.getElementById("refresh-btn");
const logListEl = document.getElementById("log-list");
const settingsMsgEl = document.getElementById("settings-msg");
const modelEl = document.getElementById("model");
const balanceEl = document.getElementById("balance");
const memoryEl = document.getElementById("memory");
const costEl = document.getElementById("cost");

const THINK_OPEN = "<thinking>";
const THINK_CLOSE = "</thinking>";

const state = {
    jobs: new Map(),     // job id -> 这条回复的 DOM 元素
    uploads: [],         // 已上传(还没发出去)的文件
    closed: false,       // 收到"自动关闭"提示后不再发消息
    timerId: null,       // 每秒空闲检测的计时器
    logs: [],            // 调用链(只放内存, 不保存)
    logFilter: "all",    // 调用链当前筛选的类型
    draft: false,        // 是不是在"新对话"界面(还没聊)
    avatarVersion: 0,    // 头像换过就加时间戳, 让浏览器重新拉图
    chatStyle: {         // 头像上方的名字 / 颜色(从 /api/ui 读)
        model_name: "模型",
        user_name: "用户",
        model_color: "#ffffff",
        user_color: "#ffffff",
    },
};

/* ---------- 小工具 ---------- */

function escapeHtml(text) {
    return String(text)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}

/* 把模型输出的 HTML 里危险的东西去掉(脚本/事件属性等) */
function sanitizeHtml(html) {
    const template = document.createElement("template");
    template.innerHTML = html;
    const blocked = "script,style,iframe,object,embed,link,meta,form,input,button,textarea,select";
    template.content.querySelectorAll(blocked).forEach((node) => node.remove());
    template.content.querySelectorAll("*").forEach((node) => {
        for (const attr of Array.from(node.attributes)) {
            const name = attr.name.toLowerCase();
            const value = attr.value || "";
            if (name.startsWith("on")) {
                node.removeAttribute(attr.name);
            } else if ((name === "href" || name === "src") && /^\s*javascript:/i.test(value)) {
                node.removeAttribute(attr.name);
            }
        }
    });
    return template.innerHTML;
}

function renderMarkdown(text) {
    const source = text || "";
    if (!window.marked) {
        return '<pre class="plain">' + escapeHtml(source) + "</pre>";
    }
    try {
        return sanitizeHtml(marked.parse(source, { breaks: true, gfm: true }));
    } catch (error) {
        return '<pre class="plain">' + escapeHtml(source) + "</pre>";
    }
}

/* 判断某个位置是不是在代码里(``` 代码块 或 ` 行内代码) —— 代码里写的 <thinking> 只是文字, 不能当标记 */
function isInsideCode(text, position) {
    // 先看 ``` 代码块: 前面有没配对的 ```, 而且后面还有 ``` 来配对
    let fenceCount = 0;
    let index = 0;
    while (true) {
        const fence = text.indexOf("```", index);
        if (fence === -1 || fence >= position) break;
        fenceCount += 1;
        index = fence + 3;
    }
    if (fenceCount % 2 === 1 && text.indexOf("```", position) !== -1) return true;

    // 再看行内代码: 同一行里前面有没配对的 `, 后面还有 `
    const lineStart = text.lastIndexOf("\n", position - 1) + 1;
    const lineEndIndex = text.indexOf("\n", position);
    const lineEnd = lineEndIndex === -1 ? text.length : lineEndIndex;
    const before = text.slice(lineStart, position);
    const after = text.slice(position, lineEnd);
    const ticksBefore = (before.match(/`/g) || []).length;
    const ticksAfter = (after.match(/`/g) || []).length;
    return ticksBefore % 2 === 1 && ticksAfter >= 1;
}

/* 找下一个"不在代码里"的标记 */
function findThinkingMarker(text, marker, from) {
    let index = from;
    while (true) {
        const found = text.indexOf(marker, index);
        if (found === -1) return -1;
        if (!isInsideCode(text, found)) return found;
        index = found + marker.length;
    }
}

/* 正文里剩下的 <thinking> 字样(不在代码里) 转义掉, 免得被当成 HTML 吞掉 */
function escapeThinkingTags(text) {
    const pattern = /<\/?thinking>/g;
    let result = "";
    let lastIndex = 0;
    let match;
    while ((match = pattern.exec(text)) !== null) {
        if (isInsideCode(text, match.index)) continue;
        result += text.slice(lastIndex, match.index);
        result += match[0].replace(/</g, "&lt;").replace(/>/g, "&gt;");
        lastIndex = match.index + match[0].length;
    }
    return result + text.slice(lastIndex);
}

/* 把 <thinking>...</thinking> 拆出来. 没闭合的当成"进行中"(pending) */
function splitThinking(text) {
    text = text || "";
    const blocks = [];
    let rest = "";
    let index = 0;
    while (index < text.length) {
        const start = findThinkingMarker(text, THINK_OPEN, index);
        if (start === -1) {
            rest += text.slice(index);
            break;
        }
        rest += text.slice(index, start);
        const contentStart = start + THINK_OPEN.length;
        const end = findThinkingMarker(text, THINK_CLOSE, contentStart);
        if (end === -1) {
            blocks.push({ text: text.slice(contentStart).trim(), pending: true });
            break;
        }
        blocks.push({ text: text.slice(contentStart, end).trim(), pending: false });
        index = end + THINK_CLOSE.length;
    }
    return { blocks, rest: rest.trim() };
}

function scrollToBottom() {
    chatEl.scrollTop = chatEl.scrollHeight;
}

function autoResizeInput() {
    msgInput.style.height = "auto";
    msgInput.style.height = Math.min(msgInput.scrollHeight, 160) + "px";
}

/* ---------- 消息渲染 ---------- */

function createDetails(className, title) {
    const details = document.createElement("details");
    details.className = className;
    const summary = document.createElement("summary");
    summary.textContent = title;
    const body = document.createElement("div");
    body.className = className === "thinking" ? "thinking-body" : "tool-body";
    details.appendChild(summary);
    details.appendChild(body);
    return { details, summary, body };
}

/* 回复里可能有多段 <thinking>, 全部合并显示成同一个"思考"折叠块 */
function renderThinkingBlocks(wrap, blocks) {
    if (!blocks || blocks.length === 0) return;
    const { details, body } = createDetails("thinking", "思考");
    if (blocks.some((block) => block.pending)) details.open = true;
    body.innerHTML = blocks.map((block) => renderMarkdown(escapeThinkingTags(block.text))).join("");
    wrap.appendChild(details);
}

/* 头像: 模型 / 用户, 默认都是 logo */
function avatarSrc(kind) {
    return "/api/avatar/" + kind + "?t=" + (state.avatarVersion || 0);
}

function avatarName(kind) {
    return kind === "model" ? (state.chatStyle.model_name || "模型") : (state.chatStyle.user_name || "用户");
}

function avatarColor(kind) {
    return kind === "model" ? (state.chatStyle.model_color || "#ffffff") : (state.chatStyle.user_color || "#ffffff");
}

/* 头像上面那行名字(字号跟「思考」一样), 颜色可以设置, 默认白色 */
function createAvatar(kind) {
    const side = document.createElement("div");
    side.className = "msg-side";
    const nameEl = document.createElement("div");
    nameEl.className = "avatar-name";
    nameEl.dataset.avatarName = kind;
    nameEl.textContent = avatarName(kind);
    nameEl.style.color = avatarColor(kind);
    const img = document.createElement("img");
    img.className = "avatar avatar-" + kind;
    img.dataset.avatarKind = kind;
    img.src = avatarSrc(kind);
    img.alt = "";
    img.draggable = false;
    side.appendChild(nameEl);
    side.appendChild(img);
    return side;
}

/* 名字 / 颜色改了之后, 聊天里已经显示的都刷一遍 */
function updateAvatarNames() {
    for (const el of document.querySelectorAll(".avatar-name[data-avatar-name]")) {
        const kind = el.dataset.avatarName;
        el.textContent = avatarName(kind);
        el.style.color = avatarColor(kind);
    }
}

async function loadUiStyle() {
    try {
        const response = await fetch("/api/ui");
        const data = await response.json();
        state.chatStyle = {
            model_name: data.model_name || "模型",
            user_name: data.user_name || "用户",
            model_color: data.model_color || "#ffffff",
            user_color: data.user_color || "#ffffff",
        };
    } catch (error) {
        // 读不到就用默认的
    }
}

/* 时间: "2026-12-27 13:10:55" / "13:10" 都显示成 "13:10" */
function shortTime(text) {
    const t = String(text || "").trim();
    if (!t) return "";
    const parts = t.split(/\s+/);
    const last = parts[parts.length - 1];
    return last.length >= 5 ? last.slice(0, 5) : t;
}

function nowTime() {
    const d = new Date();
    return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

/* 换头像后: 聊天里已经显示的头像 + 设置页的预览一起刷新 */
function refreshAvatars(kind) {
    state.avatarVersion = Date.now();
    for (const img of document.querySelectorAll("img[data-avatar-kind]")) {
        const imgKind = img.dataset.avatarKind;
        if (!kind || imgKind === kind) {
            img.src = avatarSrc(imgKind);
        }
    }
    if (kind) {
        const preview = document.getElementById("avatar-" + kind + "-preview");
        if (preview) preview.src = avatarSrc(kind);
    }
}

function appendUserMessage(text, files, timeText) {
    const wrap = document.createElement("div");
    wrap.className = "msg user";
    const content = document.createElement("div");
    content.className = "msg-content";
    const bubble = document.createElement("div");
    bubble.className = "bubble";

    let textContent = text || "";
    if (files.length > 0) {
        const lines = files.map((f) => "📎 " + f.name + "（" + f.size_text + "）").join("\n");
        textContent = textContent.trim() ? textContent + "\n\n" + lines : lines;
    }
    bubble.textContent = textContent;
    content.appendChild(bubble);

    // 用户气泡右下角: 时间 + 复制按钮
    const meta = document.createElement("div");
    meta.className = "msg-meta";
    if (timeText) {
        const timeEl = document.createElement("span");
        timeEl.className = "msg-time";
        timeEl.textContent = shortTime(timeText);
        meta.appendChild(timeEl);
    }
    meta.appendChild(makeCopyButton(textContent));
    content.appendChild(meta);

    wrap.appendChild(content);
    wrap.appendChild(createAvatar("user"));
    chatEl.appendChild(wrap);
    scrollToBottom();
}

function createJob(jobId, placeholder) {
    const wrap = document.createElement("div");
    wrap.className = "msg assistant";
    const content = document.createElement("div");
    content.className = "msg-content";
    const bubble = document.createElement("div");
    bubble.className = "bubble progress";
    bubble.textContent = placeholder || "（思考中…）";
    content.appendChild(bubble);
    wrap.appendChild(createAvatar("model"));
    wrap.appendChild(content);
    chatEl.appendChild(wrap);
    state.jobs.set(jobId, {
        wrap, content, bubble, tools: null, replyText: "",
        streamText: "", hasStream: false, renderScheduled: false,
        thinkHistory: [],
    });
    scrollToBottom();
}

/* 工具调用记录: 没有就建一个, 放在回复气泡上面(框外) */
function ensureToolLog(job) {
    if (job.tools) return job.tools;
    const tools = createDetails("tool-log", "工具调用");
    tools.details.open = true;
    job.content.insertBefore(tools.details, job.bubble);
    job.tools = tools;
    return tools;
}

/* 流式输出: 把正在收到的内容实时渲染出来(思考块 + 回复气泡) */
function renderStreaming(job) {
    const content = job.content;
    const { blocks, rest } = splitThinking(job.streamText);
    const allBlocks = (job.thinkHistory || []).concat(blocks);
    content.innerHTML = "";
    renderThinkingBlocks(content, allBlocks);
    if (job.tools) {
        content.appendChild(job.tools.details);
    }
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = renderMarkdown(escapeThinkingTags(rest));
    content.appendChild(bubble);
    job.bubble = bubble;
    scrollToBottom();
}

/* 每帧最多渲染一次, 免得模型吐字快的时候卡 */
function scheduleStreamRender(job) {
    if (job.renderScheduled) return;
    job.renderScheduled = true;
    requestAnimationFrame(() => {
        job.renderScheduled = false;
        renderStreaming(job);
    });
}

/* 收到最终回复: 思考块先显示, 正文用打字机慢慢出现 */
function finalizeJob(jobId, text) {
    const job = state.jobs.get(jobId);
    if (!job) return;
    const wrap = job.wrap;
    const content = job.content || wrap;
    const toolsEl = job.tools ? job.tools.details : null;

    content.innerHTML = "";

    const { blocks, rest } = splitThinking(text);
    const safeRest = escapeThinkingTags(rest);
    renderThinkingBlocks(content, blocks);
    if (toolsEl) {
        toolsEl.open = false;          // 回复出来了, 工具调用记录自动收起
        content.appendChild(toolsEl);
    }

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    content.appendChild(bubble);

    addCopyButton(content, rest);

    job.bubble = bubble;
    job.replyText = rest;

    if (!rest) {
        bubble.innerHTML = "";
        return;
    }
    if (job.hasStream) {
        // 已经边收边显示了, 这里直接把最终结果放上去, 不用再打字机
        bubble.innerHTML = renderMarkdown(safeRest);
        scrollToBottom();
        return;
    }
    // 打字机(没收到流式内容时用): 最多分 30 步, 每步 15ms
    const step = Math.max(1, Math.ceil(safeRest.length / 30));
    let shown = 0;
    const timer = setInterval(() => {
        shown += step;
        const visible = Math.min(shown, safeRest.length);
        bubble.innerHTML = renderMarkdown(safeRest.slice(0, visible));
        scrollToBottom();
        if (shown >= safeRest.length) {
            clearInterval(timer);
            bubble.innerHTML = renderMarkdown(safeRest);
        }
    }, 15);
}

const COPY_ICON = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M16 1H4a2 2 0 0 0-2 2v14h2V3h12V1zm3 4H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm0 16H8V7h11v14z"/></svg>';

/* 复制按钮: 用图标, 鼠标放上去 title 显示"复制" */
function makeCopyButton(text) {
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "copy-btn";
    copyBtn.title = "复制";
    copyBtn.setAttribute("aria-label", "复制");
    copyBtn.innerHTML = COPY_ICON;
    copyBtn.addEventListener("click", async () => {
        try {
            await navigator.clipboard.writeText(text);
            copyBtn.title = "已复制";
            copyBtn.classList.add("copied");
        } catch (error) {
            copyBtn.title = "复制失败";
        }
        setTimeout(() => {
            copyBtn.title = "复制";
            copyBtn.classList.remove("copied");
        }, 1200);
    });
    return copyBtn;
}

function addCopyButton(wrap, text) {
    wrap.appendChild(makeCopyButton(text));
}

function appendAssistantMessage(text) {
    const wrap = document.createElement("div");
    wrap.className = "msg assistant";
    const content = document.createElement("div");
    content.className = "msg-content";
    const { blocks, rest } = splitThinking(text || "");
    renderThinkingBlocks(content, blocks);
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = renderMarkdown(escapeThinkingTags(rest));
    content.appendChild(bubble);
    addCopyButton(content, rest);
    wrap.appendChild(createAvatar("model"));
    wrap.appendChild(content);
    chatEl.appendChild(wrap);
    scrollToBottom();
}

/* ---------- 左侧信息 ---------- */

function updateInfo(data) {
    if (data.model) modelEl.textContent = data.model;
    if (data.balance) balanceEl.textContent = data.balance;
    if (data.memory) memoryEl.textContent = data.memory.count + " / " + data.memory.max + " 条";
    if (data.cost !== undefined && data.cost !== null) costEl.textContent = data.cost;
}

async function loadInfo() {
    try {
        const response = await fetch("/api/info");
        const data = await response.json();
        updateInfo(data);
    } catch (error) {
        balanceEl.textContent = "查询失败";
    }
}

/* 新对话界面(还没开始聊): 中间显示按时间变的问候语, 输入框在下面 */
function applyDraft(draft) {
    state.draft = !!draft;
    const greeting = document.getElementById("chat-greeting");
    if (!greeting) return;
    if (state.draft) {
        const hour = new Date().getHours();
        let word = "晚上好";
        if (hour >= 5 && hour < 11) word = "早上好";
        else if (hour >= 11 && hour < 13) word = "中午好";
        else if (hour >= 13 && hour < 18) word = "下午好";
        document.getElementById("greeting-main").textContent = word;
        greeting.hidden = false;
        msgInput.placeholder = "给 MyAgent 发送消息…";
    } else {
        greeting.hidden = true;
        msgInput.placeholder = "输入消息后回车…";
    }
}

/* 启动时把记忆里以往的对话先渲染出来 */
async function loadHistory() {
    try {
        const response = await fetch("/api/history");
        const data = await response.json();
        const messages = data.messages || [];
        for (const message of messages) {
            if (message.role === "user") {
                appendUserMessage(message.content, [], message.time);
            } else {
                appendAssistantMessage(message.content);
            }
        }
        scrollToBottom();
        return data;
    } catch (error) {
        // 读不到历史就算了, 不影响接着聊
        return null;
    }
}

/* ---------- 上传 ---------- */

function renderUploads() {
    uploadList.innerHTML = "";
    state.uploads.forEach((file, index) => {
        const chip = document.createElement("span");
        chip.className = "upload-chip";
        const name = document.createElement("span");
        name.textContent = "📎 " + file.name + "（" + file.size_text + "）";
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.title = "移除";
        remove.addEventListener("click", () => {
            state.uploads.splice(index, 1);
            renderUploads();
        });
        chip.appendChild(name);
        chip.appendChild(remove);
        uploadList.appendChild(chip);
    });
}

function clearUploads() {
    state.uploads = [];
    renderUploads();
}

async function pickFiles() {
    try {
        const response = await fetch("/api/upload/pick", { method: "POST" });
        const data = await response.json();
        if (data.ok) {
            for (const file of (data.files || [])) {
                state.uploads.push(file);
            }
            renderUploads();
        } else {
            appendAssistantMessage("上传失败: " + (data.error || "未知错误"));
        }
    } catch (error) {
        appendAssistantMessage("上传失败: " + error);
    }
}

/* ---------- 发送 ---------- */

async function submitMessage() {
    if (state.closed) return;
    const text = msgInput.value;
    const files = state.uploads.map((f) => f.path);
    if (!text.trim() && files.length === 0) return;

    // 在新对话界面发第一条消息: 本地先离开这个界面, 后端会新建一个对话
    const wasDraft = state.draft;
    if (wasDraft) applyDraft(false);

    // 先把用户消息显示出来, 再清空输入
    appendUserMessage(text, state.uploads.slice(), nowTime());
    msgInput.value = "";
    autoResizeInput();
    clearUploads();

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: text, files: files }),
        });
        const data = await response.json();
        if (!data.ok) {
            appendAssistantMessage("发送失败: " + (data.error || "未知错误"));
            if (wasDraft) applyDraft(true);
        }
    } catch (error) {
        appendAssistantMessage("发送失败: " + error);
        if (wasDraft) applyDraft(true);
    }
}

/* ---------- 后端推送的事件 ---------- */

function handleEvent(event) {
    if (!event || !event.type) return;

    if (event.type === "start") {
        createJob(event.job, event.placeholder);
    } else if (event.type === "progress") {
        const job = state.jobs.get(event.job);
        if (job) {
            const tools = ensureToolLog(job);
            tools.body.textContent = (event.lines || []).join("\n");
            scrollToBottom();
        }
    } else if (event.type === "done") {
        if (!state.jobs.has(event.job)) {
            createJob(event.job, "（思考中…）");
        }
        finalizeJob(event.job, event.text || "（没有返回内容）");
    } else if (event.type === "stream_start") {
        const job = state.jobs.get(event.job);
        if (job) {
            // 新一轮(工具调用后)开始之前, 把上一轮的思考留下来, 边聊边看时也不会只剩最后一段
            job.thinkHistory = (job.thinkHistory || []).concat(splitThinking(job.streamText).blocks);
            job.streamText = "";
            job.hasStream = true;
        }
    } else if (event.type === "delta") {
        const job = state.jobs.get(event.job);
        if (job) {
            job.streamText += event.text || "";
            scheduleStreamRender(job);
        }
    } else if (event.type === "info") {
        updateInfo(event);
    } else if (event.type === "log") {
        appendLogEntry(event.entry);
    } else if (event.type === "update") {
        renderUpdate(event.status);
    } else if (event.type === "close") {
        showClose(event.text);
    }
}

function showClose(text) {
    state.closed = true;
    if (state.timerId) {
        clearInterval(state.timerId);
        state.timerId = null;
    }
    appendAssistantMessage(text || "（程序即将关闭）");
    msgInput.disabled = true;
    sendBtn.disabled = true;
    uploadBtn.disabled = true;
}

function connectEvents() {
    const source = new EventSource("/api/events");
    source.onmessage = (event) => {
        let data;
        try {
            data = JSON.parse(event.data);
        } catch (error) {
            return;
        }
        handleEvent(data);
    };
    // 断线时浏览器会自动重连, 这里不用处理
}

/* 每秒告诉后端"检查一下是不是空闲了" */
function startTimer() {
    state.timerId = setInterval(() => {
        if (state.closed) return;
        fetch("/api/timer", { method: "POST" }).catch(() => {});
    }, 1000);
}

/* ---------- 页面切换 ---------- */

function switchView(name) {
    for (const tab of document.querySelectorAll(".view-tab")) {
        tab.classList.toggle("active", tab.dataset.view === name);
    }
    for (const view of document.querySelectorAll(".view")) {
        view.classList.toggle("active", view.id === "view-" + name);
    }
    if (name === "settings") {
        loadSettings();
    } else if (name === "workspaces") {
        loadWorkspaces();
    } else if (name === "help") {
        loadHelp();
    } else if (name === "logs") {
        scrollLogsToBottom();
    } else if (name === "chat") {
        scrollToBottom();
    }
}

/* ---------- 调用链页 ---------- */

const LOG_KIND_TEXT = { think: "思考", chat: "对话", tool: "工具", error: "报错" };

function scrollLogsToBottom() {
    logListEl.scrollTop = logListEl.scrollHeight;
}

function appendLogEntry(entry) {
    state.logs.push(entry);

    const line = document.createElement("div");
    line.className = "log-line";
    line.dataset.kind = entry.kind;

    const tag = document.createElement("span");
    tag.className = "log-tag kind-" + entry.kind;
    tag.textContent = LOG_KIND_TEXT[entry.kind] || entry.kind;

    const text = document.createElement("span");
    text.className = "log-text";
    text.textContent = entry.text;

    const time = document.createElement("span");
    time.className = "log-time";
    time.textContent = entry.time;

    line.appendChild(tag);
    line.appendChild(text);
    line.appendChild(time);
    line.style.display = (state.logFilter === "all" || state.logFilter === entry.kind) ? "" : "none";
    logListEl.appendChild(line);
    scrollLogsToBottom();
}

function renderLogFilter() {
    for (const line of logListEl.children) {
        line.style.display = (state.logFilter === "all" || state.logFilter === line.dataset.kind) ? "" : "none";
    }
    for (const button of document.querySelectorAll(".log-filter")) {
        button.classList.toggle("active", button.dataset.kind === state.logFilter);
    }
}

async function loadLogs() {
    try {
        const response = await fetch("/api/logs");
        const data = await response.json();
        for (const entry of (data.logs || [])) {
            appendLogEntry(entry);
        }
    } catch (error) {
        // 读不到就算了
    }
}

/* ---------- 设置页 ---------- */

function setSettingsMsg(text, kind) {
    settingsMsgEl.textContent = text;
    settingsMsgEl.className = "settings-msg" + (kind ? " " + kind : "");
}

function setInputValue(id, value) {
    const element = document.getElementById(id);
    if (element) element.value = (value === null || value === undefined) ? "" : value;
}

function fillSettings(data) {
    const s = data.settings || {};
    const image = s.image_api || {};
    const auto = s.auto_chat || {};

    setInputValue("set-model", s.model);
    setInputValue("set-base-url", s.base_url);
    setInputValue("set-temperature", s.temperature);
    setInputValue("set-utc-offset", s.utc_offset);
    setInputValue("set-image-base-url", image.image_api_key_base_url);
    setInputValue("set-image-model", image.image_api_model);
    setInputValue("set-auto-wait", auto.wait_time !== undefined ? auto.wait_time : 120);
    setInputValue("set-auto-max", auto.max_chat_step !== undefined ? auto.max_chat_step : 3);
    setInputValue("set-personality", data.personality);
    setInputValue("set-max-tool-step", s.max_use_tool_step !== undefined ? s.max_use_tool_step : 15);
    setInputValue("set-model-name", s.chat_model_name || "模型");
    setInputValue("set-user-name", s.chat_user_name || "用户");
    setInputValue("set-model-name-color", s.chat_model_name_color || "#ffffff");
    setInputValue("set-user-name-color", s.chat_user_name_color || "#ffffff");

    const locationEl = document.getElementById("set-location");
    if (locationEl) locationEl.textContent = s.location || "—";

    const bgName = document.getElementById("bg-name");
    if (bgName) {
        bgName.textContent = s.background_image
            ? String(s.background_image).split(/[\\/]/).pop()
            : "默认";
    }

    const able = document.getElementById("set-able");
    if (able && s.agent_able) able.value = s.agent_able;
    const power = document.getElementById("set-power");
    if (power && s.agent_power) power.value = s.agent_power;
    const haveImage = document.getElementById("set-have-image-api");
    if (haveImage) haveImage.checked = !!image.have_image_api;

    document.getElementById("set-api-key").textContent = data.api_key_saved ? "已保存（系统凭据库）" : "未设置";
    document.getElementById("set-image-key").textContent = data.image_key_saved ? "已保存（系统凭据库）" : "未设置";
    document.getElementById("set-had-setting").textContent = s.had_setting ? "是" : "否";
}

async function loadSettings() {
    try {
        const response = await fetch("/api/settings");
        const data = await response.json();
        fillSettings(data);
    } catch (error) {
        setSettingsMsg("读取设置失败", "err");
    }
}

async function saveSettings() {
    const temperature = parseFloat(document.getElementById("set-temperature").value);
    const waitTime = parseInt(document.getElementById("set-auto-wait").value, 10);
    const maxStep = parseInt(document.getElementById("set-auto-max").value, 10);
    const maxToolStep = parseInt(document.getElementById("set-max-tool-step").value, 10);
    if (!Number.isFinite(temperature)) {
        setSettingsMsg("温度要填数字", "err");
        return;
    }
    if (!Number.isFinite(waitTime) || !Number.isFinite(maxStep)) {
        setSettingsMsg("自动发话的两个数都要填整数", "err");
        return;
    }
    if (!Number.isFinite(maxToolStep) || maxToolStep < 1) {
        setSettingsMsg("单轮工具调用上限要填大于 0 的整数", "err");
        return;
    }

    const payload = {
        model: document.getElementById("set-model").value,
        base_url: document.getElementById("set-base-url").value,
        agent_able: document.getElementById("set-able").value,
        agent_power: document.getElementById("set-power").value,
        temperature: temperature,
        utc_offset: document.getElementById("set-utc-offset").value,
        personality: document.getElementById("set-personality").value,
        max_use_tool_step: maxToolStep,
        chat_model_name: document.getElementById("set-model-name").value,
        chat_user_name: document.getElementById("set-user-name").value,
        chat_model_name_color: document.getElementById("set-model-name-color").value,
        chat_user_name_color: document.getElementById("set-user-name-color").value,
        image_api: {
            have_image_api: document.getElementById("set-have-image-api").checked,
            image_api_key_base_url: document.getElementById("set-image-base-url").value.trim() || null,
            image_api_model: document.getElementById("set-image-model").value.trim() || null,
        },
        auto_chat: { wait_time: waitTime, max_chat_step: maxStep },
    };

    setSettingsMsg("保存中…", "");
    try {
        const response = await fetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        const data = await response.json();
        if (data.ok) {
            await loadSettings();
            setSettingsMsg("已保存", "ok");
            loadInfo();          // 模型名/余额可能变了, 左栏刷新一下
            loadUiStyle().then(updateAvatarNames);   // 头像上方的名字/颜色也跟着变
        } else {
            setSettingsMsg("保存失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setSettingsMsg("保存失败: " + error, "err");
    }
}

/* ---------- 新对话页(所有对话的标题按钮, 像资源管理器那样排成网格) ---------- */

let workspaceData = null;      // 最近一次 /api/workspaces 的结果

function setWsMsg(text, kind) {
    const element = document.getElementById("ws-msg");
    if (!element) return;
    element.textContent = text;
    element.className = "settings-msg" + (kind ? " " + kind : "");
}

function renderWorkspaces(data) {
    workspaceData = data;
    const listEl = document.getElementById("ws-list");
    listEl.innerHTML = "";

    const rows = [];
    for (const workspace of data.workspaces || []) {
        for (const conversation of workspace.conversations || []) {
            rows.push({ workspace: workspace, conversation: conversation });
        }
    }
    if (rows.length === 0) {
        const empty = document.createElement("div");
        empty.className = "ws-empty";
        empty.textContent = "还没有对话，点右上角「新建对话」开始。";
        listEl.appendChild(empty);
        return;
    }

    for (const row of rows) {
        const conversation = row.conversation;
        const card = document.createElement("button");
        card.type = "button";
        card.className = "ws-card";
        card.dataset.conversation = conversation.id;
        card.textContent = conversation.title || "新对话";
        if (conversation.id === data.current_conversation) {
            card.classList.add("current");
        }
        card.addEventListener("click", () => {
            if (conversation.id === data.current_conversation) {
                switchView("chat");      // 就是当前这个对话, 直接回对话页
            } else {
                switchConversation(row.workspace.id, conversation.id);
            }
        });
        listEl.appendChild(card);
    }
}

async function loadWorkspaces() {
    try {
        const response = await fetch("/api/workspaces");
        const data = await response.json();
        if (!data || !Array.isArray(data.workspaces)) {
            // 页面是新的、后台还是旧版本(没重启)的情况
            setWsMsg("后台还是旧版本，请重启程序后再用", "err");
            return;
        }
        renderWorkspaces(data);
    } catch (error) {
        setWsMsg("读取对话列表失败: " + error, "err");
    }
}

async function switchConversation(workspaceId, conversationId) {
    try {
        const response = await fetch("/api/workspaces/switch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ workspace: workspaceId, conversation: conversationId }),
        });
        const data = await response.json();
        if (data.ok) {
            window.location.reload();      // 重新加载这个对话的历史
        } else {
            setWsMsg("切换失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setWsMsg("切换失败: " + error, "err");
    }
}

async function createConversation(workspaceId) {
    try {
        const response = await fetch("/api/workspaces/conversation", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ workspace: workspaceId }),
        });
        const data = await response.json();
        if (data.ok) {
            window.location.reload();
        } else {
            setWsMsg("新建对话失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setWsMsg("新建对话失败: " + error, "err");
    }
}

async function createConversation() {
    if (!workspaceData) {
        await loadWorkspaces();
    }
    const workspaceId = workspaceData && workspaceData.current_workspace;
    if (!workspaceId) {
        setWsMsg("找不到当前工作区（如果刚更新过程序，请重启一次）", "err");
        return;
    }
    try {
        const response = await fetch("/api/workspaces/conversation", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ workspace: workspaceId }),
        });
        const data = await response.json();
        if (data.ok) {
            window.location.reload();      // 新对话直接打开
        } else {
            setWsMsg("新建对话失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setWsMsg("新建对话失败: " + error, "err");
    }
}

/* ---------- 鼠标放按钮上: 幽蓝色小环(大环展开 → 小环展开 → 大环转一圈 → 收回) ---------- */

const ringEffects = new Map();

function startRingEffect(button) {
    if (!button || !button.isConnected || ringEffects.has(button)) return;
    const rect = button.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;

    const diagonal = Math.sqrt(rect.width * rect.width + rect.height * rect.height);
    const big = Math.ceil(diagonal + 18);
    const small = Math.ceil(diagonal + 6);

    const box = document.createElement("div");
    box.className = "ring-fx";
    box.style.left = (rect.left + rect.width / 2 - big / 2) + "px";
    box.style.top = (rect.top + rect.height / 2 - big / 2) + "px";
    box.style.width = big + "px";
    box.style.height = big + "px";

    const bigRing = document.createElement("div");
    bigRing.className = "ring big";
    bigRing.style.width = big + "px";
    bigRing.style.height = big + "px";
    const smallRing = document.createElement("div");
    smallRing.className = "ring small";
    smallRing.style.width = small + "px";
    smallRing.style.height = small + "px";
    box.append(bigRing, smallRing);
    document.body.appendChild(box);

    const ease = "cubic-bezier(0.22, 0.9, 0.3, 1)";
    const animations = [
        bigRing.animate(
            [{ transform: "scale(0)", opacity: 0 }, { transform: "scale(1)", opacity: 1 }],
            { duration: 280, easing: ease, fill: "forwards" }
        ),
        smallRing.animate(
            [{ transform: "scale(0)", opacity: 0 }, { transform: "scale(1)", opacity: 1 }],
            { duration: 240, delay: 280, easing: ease, fill: "forwards" }
        ),
        bigRing.animate(
            [{ transform: "scale(1) rotate(0deg)" }, { transform: "scale(1) rotate(360deg)" }],
            { duration: 520, delay: 520, easing: "cubic-bezier(0.4, 0, 0.2, 1)", fill: "forwards" }
        ),
        bigRing.animate(
            [{ transform: "scale(1)", opacity: 1 }, { transform: "scale(0.3)", opacity: 0 }],
            { duration: 260, delay: 1060, easing: "ease-in", fill: "forwards" }
        ),
        smallRing.animate(
            [{ transform: "scale(1)", opacity: 1 }, { transform: "scale(0.3)", opacity: 0 }],
            { duration: 260, delay: 1060, easing: "ease-in", fill: "forwards" }
        ),
    ];

    const entry = { box, animations };
    ringEffects.set(button, entry);
    setTimeout(() => {
        if (ringEffects.get(button) === entry) {
            ringEffects.delete(button);
            box.remove();
        }
    }, 1360);
}

function stopRingEffect(button) {
    const entry = ringEffects.get(button);
    if (!entry) return;
    ringEffects.delete(button);
    for (const animation of entry.animations) {
        try {
            animation.cancel();
        } catch (error) {
            // 忽略
        }
    }
    entry.box.remove();
}

function initRingEffects() {
    document.addEventListener("mouseover", (event) => {
        if (event.relatedTarget && event.target.contains && event.target.contains(event.relatedTarget)) {
            return;
        }
        const button = event.target.closest ? event.target.closest("button") : null;
        if (!button) return;
        startRingEffect(button);
    });
    document.addEventListener("mouseout", (event) => {
        const button = event.target.closest ? event.target.closest("button") : null;
        if (!button) return;
        if (event.relatedTarget && button.contains(event.relatedTarget)) return;
        stopRingEffect(button);
    });
}

/* ---------- 外观: 背景图 ---------- */

function applyBackground() {
    // 换图后加个时间戳, 免得浏览器拿旧缓存
    document.body.style.backgroundImage = 'url("/api/background?t=' + Date.now() + '")';
}

async function uploadBackground(file) {
    try {
        const response = await fetch("/api/background", {
            method: "POST",
            headers: { "X-File-Name": encodeURIComponent(file.name) },
            body: file,
        });
        const data = await response.json();
        if (data.ok) {
            applyBackground();
            const nameEl = document.getElementById("bg-name");
            if (nameEl) nameEl.textContent = file.name;
            setSettingsMsg("背景已更换", "ok");
        } else {
            setSettingsMsg("换背景失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setSettingsMsg("换背景失败: " + error, "err");
    }
}

async function resetBackground() {
    try {
        const response = await fetch("/api/background/reset", { method: "POST" });
        const data = await response.json();
        if (data.ok) {
            applyBackground();
            const nameEl = document.getElementById("bg-name");
            if (nameEl) nameEl.textContent = "默认";
            setSettingsMsg("已恢复默认背景", "ok");
        } else {
            setSettingsMsg("恢复失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setSettingsMsg("恢复失败: " + error, "err");
    }
}

/* ---------- 外观: 头像 ---------- */

async function uploadAvatar(kind, file) {
    try {
        const response = await fetch("/api/avatar/" + kind, {
            method: "POST",
            headers: { "X-File-Name": encodeURIComponent(file.name) },
            body: file,
        });
        const data = await response.json();
        if (data.ok) {
            refreshAvatars(kind);
            setSettingsMsg((kind === "model" ? "模型" : "用户") + "头像已更换", "ok");
        } else {
            setSettingsMsg("换头像失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setSettingsMsg("换头像失败: " + error, "err");
    }
}

async function resetAvatar(kind) {
    try {
        const response = await fetch("/api/avatar/" + kind + "/reset", { method: "POST" });
        const data = await response.json();
        if (data.ok) {
            refreshAvatars(kind);
            setSettingsMsg("已恢复默认头像", "ok");
        } else {
            setSettingsMsg("恢复失败: " + (data.error || "未知错误"), "err");
        }
    } catch (error) {
        setSettingsMsg("恢复失败: " + error, "err");
    }
}

/* ---------- 外观: 头像裁剪(像微信那样选范围) ---------- */

const CROP_STAGE = 280;    // 裁剪框边长(和 CSS 里 .crop-stage 一致)
const CROP_OUTPUT = 256;   // 输出头像的像素

const cropState = {
    kind: "model",
    url: "",
    imgW: 0,
    imgH: 0,
    scale: 1,
    x: 0,
    y: 0,
    dragging: false,
    startX: 0,
    startY: 0,
    startOffX: 0,
    startOffY: 0,
};

function cropDisplaySize() {
    const cover = Math.max(CROP_STAGE / (cropState.imgW || 1), CROP_STAGE / (cropState.imgH || 1));
    const base = cover * cropState.scale;
    return { width: cropState.imgW * base, height: cropState.imgH * base, base: base };
}

function cropRender() {
    const img = document.getElementById("crop-image");
    if (!img || !cropState.imgW) return;
    const size = cropDisplaySize();
    const maxX = Math.max(0, (size.width - CROP_STAGE) / 2);
    const maxY = Math.max(0, (size.height - CROP_STAGE) / 2);
    cropState.x = Math.min(maxX, Math.max(-maxX, cropState.x));
    cropState.y = Math.min(maxY, Math.max(-maxY, cropState.y));
    img.style.width = size.width + "px";
    img.style.height = size.height + "px";
    img.style.left = (CROP_STAGE / 2 - size.width / 2 + cropState.x) + "px";
    img.style.top = (CROP_STAGE / 2 - size.height / 2 + cropState.y) + "px";
    const zoom = document.getElementById("crop-zoom");
    if (zoom) zoom.value = String(cropState.scale);
}

function openAvatarCrop(kind, file) {
    const dialog = document.getElementById("crop-dialog");
    const img = document.getElementById("crop-image");
    if (!dialog || !img) return;
    if (cropState.url) URL.revokeObjectURL(cropState.url);
    cropState.kind = kind;
    cropState.scale = 1;
    cropState.x = 0;
    cropState.y = 0;
    cropState.dragging = false;
    cropState.url = URL.createObjectURL(file);
    img.onload = () => {
        cropState.imgW = img.naturalWidth || 1;
        cropState.imgH = img.naturalHeight || 1;
        cropRender();
    };
    img.src = cropState.url;
    const zoom = document.getElementById("crop-zoom");
    if (zoom) zoom.value = "1";
    dialog.hidden = false;
}

function closeAvatarCrop() {
    const dialog = document.getElementById("crop-dialog");
    if (dialog) dialog.hidden = true;
    if (cropState.url) {
        URL.revokeObjectURL(cropState.url);
        cropState.url = "";
    }
}

function applyAvatarCrop() {
    const img = document.getElementById("crop-image");
    if (!img || !cropState.imgW) return;
    const size = cropDisplaySize();
    const left = CROP_STAGE / 2 - size.width / 2 + cropState.x;
    const top = CROP_STAGE / 2 - size.height / 2 + cropState.y;
    const sx = (0 - left) / size.base;
    const sy = (0 - top) / size.base;
    const sourceSize = CROP_STAGE / size.base;
    const canvas = document.createElement("canvas");
    canvas.width = CROP_OUTPUT;
    canvas.height = CROP_OUTPUT;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, sx, sy, sourceSize, sourceSize, 0, 0, CROP_OUTPUT, CROP_OUTPUT);
    const kind = cropState.kind;
    canvas.toBlob((blob) => {
        if (!blob) {
            setSettingsMsg("裁剪失败", "err");
            return;
        }
        closeAvatarCrop();
        uploadAvatar(kind, new File([blob], "avatar.png", { type: "image/png" }));
    }, "image/png");
}

/* ---------- 设置页 → 说明 ---------- */

async function loadHelp() {
    const versionEl = document.getElementById("help-version");
    const settingsEl = document.getElementById("help-settings");
    const toolsEl = document.getElementById("help-tools");
    const changelogEl = document.getElementById("help-changelog");
    if (!settingsEl) return;
    try {
        const response = await fetch("/api/help");
        const data = await response.json();
        if (versionEl) versionEl.textContent = "v" + (data.version || "?");
        settingsEl.innerHTML = "";
        for (const item of (data.settings || [])) {
            const row = document.createElement("div");
            row.className = "help-item";
            const name = document.createElement("div");
            name.className = "help-name";
            name.textContent = item.name || "";
            const desc = document.createElement("div");
            desc.className = "help-desc";
            desc.textContent = item.desc || "";
            row.appendChild(name);
            row.appendChild(desc);
            settingsEl.appendChild(row);
        }
        if (toolsEl) {
            toolsEl.innerHTML = "";
            for (const item of (data.tools || [])) {
                const row = document.createElement("div");
                row.className = "help-item";
                const name = document.createElement("div");
                name.className = "help-name";
                name.textContent = "[" + item.name + "]";
                const desc = document.createElement("div");
                desc.className = "help-desc";
                desc.textContent = item.description || "";
                row.appendChild(name);
                row.appendChild(desc);
                toolsEl.appendChild(row);
            }
        }
        if (changelogEl) {
            changelogEl.innerHTML = data.changelog
                ? renderMarkdown(data.changelog)
                : '<div class="help-desc">CHANGELOG.md 里没找到这个版本的说明</div>';
        }
    } catch (error) {
        settingsEl.innerHTML = '<div class="help-desc">说明加载失败</div>';
    }
}

/* ---------- 更新按钮 ---------- */

let updateStatus = null;

function renderUpdate(status) {
    if (!status) return;
    updateStatus = status;
    const button = document.getElementById("update-btn");
    if (!button) return;
    button.classList.remove("available", "failed");
    button.title = "";
    if (status.updating) {
        button.textContent = status.message || "正在更新…";
        if (status.message && status.message.indexOf("正在重启程序") !== -1) {
            scheduleRestartHint();
        }
    } else if (!status.checked) {
        button.textContent = "检查更新中…";
    } else if (status.error) {
        button.classList.add("failed");
        button.textContent = "检查更新失败";
        button.title = status.error;
    } else if (status.available) {
        button.classList.add("available");
        button.textContent = "待更新";
        button.title = "发现新版本 " + status.latest + "（当前 " + status.current + "），点一下更新";
    } else {
        button.textContent = "当前已是最新版本";
        button.title = "当前版本 " + status.current;
    }
}

let restartHintTimer = null;

/* 点了更新、程序正在重启: 过一会儿旧页面连不上后台了, 给个提示 */
function scheduleRestartHint() {
    if (restartHintTimer) return;
    restartHintTimer = setTimeout(async () => {
        try {
            const response = await fetch("/api/update", { cache: "no-store" });
            if (response.ok) return;           // 程序还在跑, 不动
        } catch (error) {
            // 旧进程已经退出, 正常
        }
        const button = document.getElementById("update-btn");
        if (button) {
            button.classList.remove("available");
            button.textContent = "没看到新窗口？请手动打开 MyAgent.exe";
            button.title = "更新成功后新程序会自动启动；没起来的话手动打开程序目录里的 MyAgent.exe，更新过程记录在 update_log.txt";
        }
    }, 15000);
}

async function loadUpdate() {    try {
        const response = await fetch("/api/update");
        const data = await response.json();
        renderUpdate(data.status);
    } catch (error) {
        // 读不到就先用默认的"检查更新中…"
    }
}

async function onUpdateClick() {
    if (updateStatus && updateStatus.updating) return;
    if (updateStatus && updateStatus.available && updateStatus.checked) {
        try {
            const response = await fetch("/api/update", { method: "POST" });
            const data = await response.json();
            if (!data.ok) {
                renderUpdate(Object.assign({}, updateStatus, { error: data.error || "更新失败" }));
            }
        } catch (error) {
            renderUpdate(Object.assign({}, updateStatus, { error: String(error) }));
        }
        return;
    }
    // 已经是最新 / 上次失败 → 重新检查一次
    const button = document.getElementById("update-btn");
    if (button) button.textContent = "检查更新中…";
    try {
        await fetch("/api/update/check", { method: "POST" });
    } catch (error) {
        // 请求都发不出去就保持原样
    }
}

/* ---------- 启动 ---------- */

async function init() {
    initRingEffects();
    await loadUiStyle();

    const historyData = await loadHistory();
    applyDraft(historyData && historyData.draft);
    await loadLogs();
    loadInfo();
    loadUpdate();
    loadHelp();
    connectEvents();
    startTimer();

    refreshBtn.addEventListener("click", loadInfo);
    sendBtn.addEventListener("click", submitMessage);

    // 鼠标在左侧信息栏上移动: 出现一个跟着鼠标的黑圆圈, 文字压在圆圈上面
    const infoBox = document.querySelector(".info_box");
    const infoCursor = document.getElementById("info-cursor");
    if (infoBox && infoCursor) {
        infoBox.addEventListener("mousemove", (event) => {
            const rect = infoBox.getBoundingClientRect();
            infoCursor.style.left = (event.clientX - rect.left) + "px";
            infoCursor.style.top = (event.clientY - rect.top) + "px";
            infoCursor.classList.add("show");
        });
        infoBox.addEventListener("mouseleave", () => infoCursor.classList.remove("show"));
    }

    msgInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            submitMessage();
        }
    });
    msgInput.addEventListener("input", autoResizeInput);

    uploadBtn.addEventListener("click", pickFiles);

    // 顶栏页签
    for (const tab of document.querySelectorAll(".view-tab")) {
        tab.addEventListener("click", () => switchView(tab.dataset.view));
    }

    // 调用链筛选
    for (const button of document.querySelectorAll(".log-filter")) {
        button.addEventListener("click", () => {
            state.logFilter = button.dataset.kind;
            renderLogFilter();
        });
    }

    // 设置页左侧分类
    for (const nav of document.querySelectorAll(".set-nav")) {
        nav.addEventListener("click", () => {
            const section = nav.dataset.section;
            for (const item of document.querySelectorAll(".set-nav")) {
                item.classList.toggle("active", item === nav);
            }
            for (const block of document.querySelectorAll(".set-section")) {
                block.classList.toggle("active", block.dataset.section === section);
            }
            document.getElementById("settings-title").textContent = nav.textContent;
            setSettingsMsg("", "");
        });
    }
    document.getElementById("settings-save").addEventListener("click", saveSettings);

    // API Key: 点「设置」按钮弹框填新的 Key
    const apiKeyBtn = document.getElementById("set-api-key-btn");
    const apiKeyDialog = document.getElementById("apikey-dialog");
    const apiKeyInput = document.getElementById("apikey-input");
    if (apiKeyBtn && apiKeyDialog && apiKeyInput) {
        const closeApiKey = () => {
            apiKeyDialog.hidden = true;
            apiKeyInput.value = "";
        };
        apiKeyBtn.addEventListener("click", () => {
            apiKeyInput.value = "";
            apiKeyDialog.hidden = false;
            apiKeyInput.focus();
        });
        const cancelBtn = document.getElementById("apikey-cancel");
        if (cancelBtn) cancelBtn.addEventListener("click", closeApiKey);
        apiKeyDialog.addEventListener("click", (event) => {
            if (event.target === apiKeyDialog) closeApiKey();
        });
        const saveApiKey = async () => {
            const key = apiKeyInput.value.trim();
            if (!key) {
                setSettingsMsg("API Key 不能为空", "err");
                return;
            }
            try {
                const response = await fetch("/api/settings/api-key", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ api_key: key }),
                });
                const data = await response.json();
                if (data.ok) {
                    closeApiKey();
                    setSettingsMsg("API Key 已保存", "ok");
                    loadSettings();
                } else {
                    setSettingsMsg("保存失败: " + (data.error || "未知错误"), "err");
                }
            } catch (error) {
                setSettingsMsg("保存失败: " + error, "err");
            }
        };
        const saveBtn = document.getElementById("apikey-save");
        if (saveBtn) saveBtn.addEventListener("click", saveApiKey);
        apiKeyInput.addEventListener("keydown", (event) => {
            if (event.key === "Enter") saveApiKey();
        });
    }

    // 外观: 背景图选择 / 恢复默认
    const bgChoose = document.getElementById("bg-choose");
    const bgInput = document.getElementById("bg-input");
    if (bgChoose && bgInput) {
        bgChoose.addEventListener("click", () => bgInput.click());
        bgInput.addEventListener("change", () => {
            const file = bgInput.files && bgInput.files[0];
            bgInput.value = "";
            if (file) {
                uploadBackground(file);
            }
        });
    }
    const bgReset = document.getElementById("bg-reset");
    if (bgReset) {
        bgReset.addEventListener("click", resetBackground);
    }

    // 外观: 头像(模型 / 用户)选择 / 恢复默认
    for (const kind of ["model", "user"]) {
        const choose = document.getElementById("avatar-" + kind + "-choose");
        const input = document.getElementById("avatar-" + kind + "-input");
        if (choose && input) {
            choose.addEventListener("click", () => input.click());
            input.addEventListener("change", () => {
                const file = input.files && input.files[0];
                input.value = "";
                if (file) {
                    openAvatarCrop(kind, file);
                }
            });
        }
        const reset = document.getElementById("avatar-" + kind + "-reset");
        if (reset) {
            reset.addEventListener("click", () => resetAvatar(kind));
        }
    }

    // 头像裁剪弹窗: 拖动 / 滚轮 / 滑块 / 确定 / 取消
    const cropStage = document.getElementById("crop-stage");
    if (cropStage) {
        cropStage.addEventListener("pointerdown", (event) => {
            cropState.dragging = true;
            cropState.startX = event.clientX;
            cropState.startY = event.clientY;
            cropState.startOffX = cropState.x;
            cropState.startOffY = cropState.y;
            event.preventDefault();
        });
        window.addEventListener("pointermove", (event) => {
            if (!cropState.dragging) return;
            cropState.x = cropState.startOffX + (event.clientX - cropState.startX);
            cropState.y = cropState.startOffY + (event.clientY - cropState.startY);
            cropRender();
        });
        window.addEventListener("pointerup", () => {
            cropState.dragging = false;
        });
        cropStage.addEventListener("wheel", (event) => {
            event.preventDefault();
            cropState.scale = Math.min(4, Math.max(1, cropState.scale * (event.deltaY > 0 ? 0.92 : 1.08)));
            cropRender();
        }, { passive: false });
    }
    const cropZoom = document.getElementById("crop-zoom");
    if (cropZoom) {
        cropZoom.addEventListener("input", () => {
            cropState.scale = Math.min(4, Math.max(1, parseFloat(cropZoom.value) || 1));
            cropRender();
        });
    }
    const cropOk = document.getElementById("crop-ok");
    if (cropOk) cropOk.addEventListener("click", applyAvatarCrop);
    const cropCancel = document.getElementById("crop-cancel");
    if (cropCancel) cropCancel.addEventListener("click", closeAvatarCrop);
    const cropDialog = document.getElementById("crop-dialog");
    if (cropDialog) {
        cropDialog.addEventListener("click", (event) => {
            if (event.target === cropDialog) closeAvatarCrop();
        });
    }

    // 顶栏: 更新按钮
    const updateBtn = document.getElementById("update-btn");
    if (updateBtn) {
        updateBtn.addEventListener("click", onUpdateClick);
    }

    // 新对话页: 新建对话按钮
    const wsNewBtn = document.getElementById("ws-new-btn");
    if (wsNewBtn) {
        wsNewBtn.addEventListener("click", createConversation);
    }
}

window.addEventListener("DOMContentLoaded", init);
