/* ===== 网页版前端逻辑 =====
   和原来 Gradio 版做的事一样: 发消息、显示进度、打字机、思考折叠、
   左侧信息(余额/记忆/上次消耗)、上传文件、空闲自动发话(由后端通过 SSE 推送)
*/

"use strict";

const chatEl = document.getElementById("chat");
const msgInput = document.getElementById("msg-input");
const sendBtn = document.getElementById("send-btn");
const uploadBtn = document.getElementById("upload-btn");
const fileInput = document.getElementById("file-input");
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

/* 把 <thinking>...</thinking> 拆出来. 没闭合的当成"进行中"(pending) */
function splitThinking(text) {
    text = text || "";
    const blocks = [];
    let rest = "";
    let index = 0;
    while (index < text.length) {
        const start = text.indexOf(THINK_OPEN, index);
        if (start === -1) {
            rest += text.slice(index);
            break;
        }
        rest += text.slice(index, start);
        const contentStart = start + THINK_OPEN.length;
        const end = text.indexOf(THINK_CLOSE, contentStart);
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
    body.innerHTML = blocks.map((block) => renderMarkdown(block.text)).join("");
    wrap.appendChild(details);
}

function appendUserMessage(text, files) {
    const wrap = document.createElement("div");
    wrap.className = "msg user";
    const bubble = document.createElement("div");
    bubble.className = "bubble";

    let content = text || "";
    if (files.length > 0) {
        const lines = files.map((f) => "📎 " + f.name + "（" + f.size_text + "）").join("\n");
        content = content.trim() ? content + "\n\n" + lines : lines;
    }
    bubble.textContent = content;
    wrap.appendChild(bubble);
    chatEl.appendChild(wrap);
    scrollToBottom();
}

function createJob(jobId, placeholder) {
    const wrap = document.createElement("div");
    wrap.className = "msg assistant";
    const bubble = document.createElement("div");
    bubble.className = "bubble progress";
    bubble.textContent = placeholder || "（思考中…）";
    wrap.appendChild(bubble);
    chatEl.appendChild(wrap);
    state.jobs.set(jobId, {
        wrap, bubble, tools: null, replyText: "",
        streamText: "", hasStream: false, renderScheduled: false,
    });
    scrollToBottom();
}

/* 工具调用记录: 没有就建一个, 放在回复气泡上面(框外) */
function ensureToolLog(job) {
    if (job.tools) return job.tools;
    const tools = createDetails("tool-log", "工具调用");
    tools.details.open = true;
    job.wrap.insertBefore(tools.details, job.bubble);
    job.tools = tools;
    return tools;
}

/* 流式输出: 把正在收到的内容实时渲染出来(思考块 + 回复气泡) */
function renderStreaming(job) {
    const wrap = job.wrap;
    const { blocks, rest } = splitThinking(job.streamText);
    wrap.innerHTML = "";
    renderThinkingBlocks(wrap, blocks);
    if (job.tools) {
        wrap.appendChild(job.tools.details);
    }
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = renderMarkdown(rest);
    wrap.appendChild(bubble);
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
    const toolsEl = job.tools ? job.tools.details : null;

    wrap.innerHTML = "";

    const { blocks, rest } = splitThinking(text);
    renderThinkingBlocks(wrap, blocks);
    if (toolsEl) {
        toolsEl.open = false;          // 回复出来了, 工具调用记录自动收起
        wrap.appendChild(toolsEl);
    }

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    wrap.appendChild(bubble);

    addCopyButton(wrap, rest);

    job.bubble = bubble;
    job.replyText = rest;

    if (!rest) {
        bubble.innerHTML = "";
        return;
    }
    if (job.hasStream) {
        // 已经边收边显示了, 这里直接把最终结果放上去, 不用再打字机
        bubble.innerHTML = renderMarkdown(rest);
        scrollToBottom();
        return;
    }
    // 打字机(没收到流式内容时用): 最多分 30 步, 每步 15ms
    const step = Math.max(1, Math.ceil(rest.length / 30));
    let shown = 0;
    const timer = setInterval(() => {
        shown += step;
        const visible = Math.min(shown, rest.length);
        bubble.innerHTML = renderMarkdown(rest.slice(0, visible));
        scrollToBottom();
        if (shown >= rest.length) {
            clearInterval(timer);
            bubble.innerHTML = renderMarkdown(rest);
        }
    }, 15);
}

function addCopyButton(wrap, text) {
    const copyBtn = document.createElement("button");
    copyBtn.className = "copy-btn";
    copyBtn.textContent = "复制";
    copyBtn.addEventListener("click", async () => {
        try {
            await navigator.clipboard.writeText(text);
            copyBtn.textContent = "已复制";
        } catch (error) {
            copyBtn.textContent = "复制失败";
        }
        setTimeout(() => { copyBtn.textContent = "复制"; }, 1200);
    });
    wrap.appendChild(copyBtn);
}

function appendAssistantMessage(text) {
    const wrap = document.createElement("div");
    wrap.className = "msg assistant";
    const { blocks, rest } = splitThinking(text || "");
    renderThinkingBlocks(wrap, blocks);
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = renderMarkdown(rest);
    wrap.appendChild(bubble);
    addCopyButton(wrap, rest);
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
                appendUserMessage(message.content, []);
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

async function uploadFiles(fileList) {
    for (const file of fileList) {
        try {
            const response = await fetch("/api/upload", {
                method: "POST",
                headers: { "X-File-Name": encodeURIComponent(file.name) },
                body: file,
            });
            const data = await response.json();
            if (data.ok) {
                state.uploads.push(data);
            } else {
                appendAssistantMessage("上传失败: " + (data.error || "未知错误"));
            }
        } catch (error) {
            appendAssistantMessage("上传失败: " + error);
        }
        renderUploads();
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
    appendUserMessage(text, state.uploads.slice());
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

    const locationEl = document.getElementById("set-location");
    if (locationEl) locationEl.textContent = s.location || "—";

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
    if (!Number.isFinite(temperature)) {
        setSettingsMsg("温度要填数字", "err");
        return;
    }
    if (!Number.isFinite(waitTime) || !Number.isFinite(maxStep)) {
        setSettingsMsg("自动发话的两个数都要填整数", "err");
        return;
    }

    const payload = {
        model: document.getElementById("set-model").value,
        base_url: document.getElementById("set-base-url").value,
        agent_able: document.getElementById("set-able").value,
        agent_power: document.getElementById("set-power").value,
        temperature: temperature,
        utc_offset: document.getElementById("set-utc-offset").value,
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

/* ---------- 启动 ---------- */

async function init() {
    const historyData = await loadHistory();
    applyDraft(historyData && historyData.draft);
    await loadLogs();
    loadInfo();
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

    uploadBtn.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => {
        const files = Array.from(fileInput.files);
        fileInput.value = "";
        uploadFiles(files);
    });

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

    // 新对话页: 新建对话按钮
    const wsNewBtn = document.getElementById("ws-new-btn");
    if (wsNewBtn) {
        wsNewBtn.addEventListener("click", createConversation);
    }
}

window.addEventListener("DOMContentLoaded", init);
