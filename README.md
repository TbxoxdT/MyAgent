# === encoding: utf-8 ===
# === language and version: python 3.14.5 ===
# === project name: my_agent ===
# === version: v1.1.4 ===

# my_agent —— 一个自己搭的 AI Agent

一个用 Python 从零写起的桌面 AI 助手：有图形界面、能调用真实工具（读写文件、查目录、上网）、
有跨对话的记忆、有分级权限、能查账户余额。

它不是一个"套壳聊天框"，而是把 Agent 该有的几块东西一块块手写出来：
**启动自检 → 设置向导 → 组装上下文 → 调模型 → 判断要不要用工具 → 执行工具 → 回填结果 → 存记忆**。

目标很简单：让它真的能干点活，而不是只会聊天。

---

## 一、现在能做什么

- **图形界面**：网页版（HTML / CSS / JS，后端用 Python 标准库 http.server），顶栏切换「对话 / 调用链 / 设置 / 新对话 / 说明」；顶栏右边有更新按钮（启动时查 GitHub 最新 tag，有新版按钮变蓝显示「待更新」，否则白色「当前已是最新版本」，点一下自动更新）；说明页列出版本 / 设置的作用与改法 / 工具作用 / 当前版本更新内容；左侧信息栏（模型 / 余额 / 记忆 / 上次消耗 / 刷新），右侧对话区，铺满窗口；调用链只记本次运行（思考 / 对话 / 工具 / 报错），关闭不保存
- **新对话**：打开程序先看到按时间变的问候语 + 输入框（早上好 / 中午好 / 下午好 / 晚上好）；发第一条消息才建新对话，先点老对话就直接打开它。「新对话」页把全部对话的标题排成资源管理器那样的网格，当前对话白框选中；每个对话单独一个记忆文件，放在 `memory/conversations/<对话id>.json`（main_memory.json 只留空数组给开机自检）；目录记录在 workspaces.json；`location` 和默认工作区目录都固定为程序根目录（BASE_PATH，设置页只显示）；在新对话界面不会自动发话
- **背景图**：默认是静态星空紫图；「设置 → 外观」可以选本地图片当背景（存到程序目录的 `background/`），或一键恢复默认
- **开机视频**：自检完成后后台全屏播放（强制最上层、只认 ESC、没有暂停/快进/倒放、播完自动关）；启动顺序是视频 → 主界面
- **上传文件**：点 📎 弹系统文件选择框；上传文件夹里有《源文件信息.md》记着 副本路径 / 原文件路径 / 大小 / 类型 / 权限 / md5 / 上传时间；读用副本、改删原文件用原文件路径
- **15 个真实工具**：`thinking` 记思考 / `creat_file` 建文件 / `delete_file` 删文件 / `read_file` 读文件 / `write_file` 写文件 / `go_internet` 爬网页（文本 / 链接 / 图片 / 视频 / 文件） / `run_file` 运行文件 / `get_now_time` 取时间 / `run_powershell` 跑 PowerShell / `creat_docker_env` 建 Docker 沙箱 / `find_path` 找路径 / `creat_image` 生图 / `look_image` 识图 / `take_screenshot` 截屏 / `read_skill` 读 skill
- **skill（技能说明书）**：`skill/` 文件夹里放着做某类事的固定做法和规范（`about_file` 文件操作 / `coding` 写代码 / `get_agent_message` 查自身文件夹和系统信息 / `powershell` PowerShell 使用规范），模型做事前先 `read_skill` 读；work 提示词里写了什么时候该读哪个
- **头像 / 人设**：设置里可以分别给「模型头像 / 用户头像」选图片（圆形显示，带裁剪框，默认 logo）；「用户提示词（人设）」也能在设置里改；「单轮工具调用上限」同样可调
- **工具自动循环**：模型自己决定调哪个工具，最多连续 5 步，执行结果自动回填给模型
- **跨对话记忆**：每个对话单独一个记忆文件 `memory/conversations/<对话id>.json`，下次启动接着聊；发给模型的只有**对话记忆**（user + 最终 assistant 回复），工具调用和工具结果只存不发送，省 token
- **三档权限**：高 / 普通 / 低，对应三套安全提示词，限制它能碰哪些文件
- **两种人设风格**：工作 / 聊天，对应不同的性格提示词和温度（0.2 / 0.8）
- **余额查询**：支持 DeepSeek 和 Kimi（其余服务商没有公开接口，会明确提示）
- **开机自检**：检查密钥、配置文件、提示词、记忆文件、API 连通性
- **调用日志**：每次启动往 `use_journal.txt` 追加一行记录
- **首次运行向导**：7 个问题配好全部参数，不用手改 JSON

---

## 二、目录结构

```
my_agent/
├── main.py                     启动入口: 自检 → 读设置 → 起界面
├── agent_function_main.py      一次对话的总调度(写记忆标记 + 调模型 + 进工具循环)
├── setting.json                用户设置(模型、权限、温度、时区…)
├── total_system_prompt.json    三段系统提示词
├── tool_calling.json           工具的"说明书"(OpenAI tools 格式, 给模型看的)
├── use_journal.txt             启动日志
│
├── function/                   底层功能, 一个文件一件事
│   ├── power_on_self_test.py   开机自检
│   ├── boot_video.py           开机视频(全屏置顶, ESC 退出)
│   ├── sum_message.py          组装要发给模型的消息(提示词 + 记忆 + 用户输入)
│   ├── send_data.py            唯一碰网络的地方(调模型), 顺便读温度
│   ├── work.py                 工具调用循环
│   ├── add_memory.py           往记忆文件追加一条
│   ├── get_balance.py          查余额(按服务商分派)
│   ├── get_path.py             路径工具(源码 / exe 都能取对根目录)
│   ├── get_time.py             取当前时间
│   ├── get_location.py         取时区
│   ├── get_api_key.py          从系统密钥库取 api_key
│   ├── write_use_journal.py    写启动日志
│   ├── popup_window.py         tkinter 弹窗
│   └── show_error.py           把异常转成一句人话
│
├── tool/                       模型可以调用的工具
│   ├── thinking_tool.py        读写思考过程(临时记忆, 每个对话一个)
│   ├── creat_file_tool.py      建空文件(不覆盖)
│   ├── delete_file_tool.py     删文件
│   ├── read_file_tool.py       读文件
│   ├── write_file_tool.py      写 / 追加文件
│   ├── find_file_path.py       递归找文件
│   ├── find_dir_path.py        递归找文件夹
│   ├── go_internet_tool.py     爬网页(文本 / 链接 / 图片 / 视频 / 文件)
│   └── read_skill_tool.py      读 skill(技能说明书)
│
├── skill/                      skill(技能说明书), 模型做某类事前先 [read_skill] 读
│   ├── about_file.md           文件操作的固定做法
│   ├── coding.md               写代码 / 写脚本的习惯
│   ├── get_agent_message.md    查自身文件夹 / 系统信息
│   └── powershell.md           [run_powershell] 的使用规范
│
├── system_prompt/              三段提示词的"拼装车间"
│   ├── system_prompt_main.py   入口: 依次调用下面三个
│   ├── person_system_prompt.py 人设 + 偏工作/偏聊天段落 + 温度
│   ├── safe_system_prompt.py   按权限写安全边界
│   └── work_system_prompt.py   工作流(五阶段 + 输出格式)
│
├── user_setting/               首次运行的设置向导
│   ├── user_setting_main.py    向导主流程(tkinter 循环弹窗)
│   └── save_*.py               7 个模块, 各管一个设置项
│
├── The_UI/                     网页版界面
│   ├── UI_main.py              启动入口(起服务器 + 开浏览器)
│   ├── web_server.py           后端(http.server + SSE 推送 + 空闲检测)
│   ├── updater.py              自更新(查 GitHub 最新 tag / 下载 Release zip 替换程序)
│   ├── workspace_store.py      工作区 / 对话(每个对话单独记忆)
│   └── web/                    前端: index.html / style.css / app.js / marked.min.js / logo.png / default_background.jpg
│
├── resources/                  出厂模板(首次运行复制到程序目录)
│   ├── setting.json            默认设置(不含 location，程序自己写)
│   ├── total_system_prompt.json 提示词空壳
│   ├── tool_calling.json       工具表
│   ├── main_memory.json        空记忆(自检占位)
│   ├── conversations/empty.json 新对话记忆模板
│   ├── boot_video.mp4          开机视频
│   ├── CHANGELOG.md            更新日志(给说明页读)│   └── logo_photo.ico / .jpg   图标
│
├── memory/                     记忆
│   ├── main_memory.json        开机自检用的空占位(真正的对话记忆在 conversations/)
│   ├── conversations/          每个对话一个 <对话id>.json
│   ├── conversations/item_memory/<对话id>.md  临时思考, 每个对话一个 (thinking 工具读写)
│   └── forever_memory.md       长期记忆(预留)
│
└── development_words/          开发笔记、规范、架构草图
```

---

## 三、快速开始

### 环境

- Windows（用到 keyring 的凭据管理器和 tkinter）
- Python 3.14.5（项目自带 `.venv`）

### 依赖

```
openai        # 调模型(OpenAI 兼容接口)
requests      # 余额查询
keyring       # 把 api_key 存进系统凭据库, 不写明文
python-dotenv # 早期版本用来读 .env, 现在基本闲置
```

界面不再依赖 gradio: 前端是 `The_UI/web/` 里的纯 HTML/CSS/JS，后端用标准库 `http.server`。

### 运行

```powershell
cd D:\my_agent
D:\my_agent\.venv\Scripts\python.exe main.py
```

首次启动会依次做：自检 → 发现 `had_setting` 是 `false` → 弹设置向导 → 存盘后**直接进界面**。

如果自检阶段就退出了（比如系统凭据库里还没有 api_key），先单独跑一次向导：

```powershell
D:\my_agent\.venv\Scripts\python.exe D:\my_agent\user_setting\user_setting_main.py
```

---

## 四、首次运行：设置向导

依次弹 6 个窗（最后一项是程序自动填的），全部确认后才写文件：

| 顺序 | 问题 | 存到哪 | 谁负责存 |
|---|---|---|---|
| 1 | 用哪家模型 | `setting.json` → `base_url` | `save_what_ai.py` |
| 2 | 这家的哪个模型 | `setting.json` → `model` | `save_model.py` |
| 3 | 填 api_key | 系统凭据库（**不写文件**） | `save_api_key.py` |
| 4 | 人设：默认 / 自己写 | `total_system_prompt.json` | `save_personality.py` |
| 5 | 权限：高 / 普通 / 低 | `setting.json` → `agent_power` | `save_agent_power.py` |
| 6 | 用途：工作 / 聊天 | `setting.json` → `agent_able` | `save_agent_able.py` |
| — | 程序目录 + 时区（自动） | `location` / `utc_offset` | `save_system_power.py` |

向导跑完还会顺手做两件事：把三段系统提示词拼好（`set_system_prompt`）、把 `had_setting` 置为 `true`。

---

## 五、一次对话是怎么走的

```
用户输入
   │
   ▼
add_memory(轮次开始标记 INSULATION_CMD)
   │
   ▼
sum_message: 系统提示词 + 历史记忆(截断/过滤标记) + 本次输入  → messages
   │
   ▼
send_data → 模型  → 返回
   │
   ▼
work: 有没有 tool_calls ?
   ├── 没有 → 直接返回文本给用户
   └── 有   → 逐个执行工具 → 结果作为 role=tool 塞回 messages → 再请求一次
              （最多 5 步, 超了就收摊）
   │
   ▼
add_memory(轮次结束标记 INSULATION_CMD_END)
```

几个刻意的设计：

- **只有 `send_data.py` 碰网络**。换模型、加重试、改温度都只改这一处。
- **温度不进函数参数**，`send_data` 每次自己去 `setting.json` 读，改完下一条消息就生效。
- **工具的错误不抛给模型**，包成一句文本回填，模型自己决定重试还是换方案。
- **记忆只在"整轮结束"时可靠落盘**，避免留下"有 tool_calls 没有 tool 回复"的孤儿消息。

---

## 六、工具清单

模型看到的说明书是 `tool_calling.json`，实际执行在 `tool/`，两者靠名字对上（`work.py` 里的 `tools_map`）。

| 工具名 | 参数 | 作用 |
|---|---|---|
| `thinking` | `use_mod`(read/write), `thinking_text` | 把思考过程写进这个对话的临时记忆 `memory/conversations/item_memory/<对话id>.md` 或读出来（每个对话单独一个） |
| `creat_file` | `file_path`, `encoding` | 建一个空文件，**绝不覆盖**已有文件 |
| `delete_file` | `file_path` | 删文件（不能删文件夹） |
| `read_file` | `file_path`, `encoding` | 读文件内容 |
| `write_file` | `file_path`, `write_message`, `mode`, `encoding` | 写文件，默认 `a` 追加，`w` 覆盖 |
| `go_internet` | `url`, `types`, `save_dir`, `max_files`, `max_size_mb`, `text_limit` | 爬网页（带简单反爬绕过：换 UA / 补 Referer / 重试）：文本、超链接返回给模型；图片 / 视频 / 其它文件保存到 `save_dir`（默认程序目录 `downloads`），只报成功没有和路径，不把二进制内容发给模型 |
| `read_skill` | `skill_name` | 读 `skill/` 里的 skill；不传名字就列出所有 skill（名字 + 简介），传名字返回全文 |
| `run_file` | `file_path`, `file_args`, `encoding` | 运行 `.exe/.bat/.py` 等文件（超时 20 秒） |
| `get_now_time` | — | 取当前日期时间 |
| `run_powershell` | `command` | 在 Windows 上执行单条 PowerShell 命令 |
| `creat_docker_env` | `code_string` | 在 Docker 沙箱里执行 Python 代码 |
| `find_path` | `directory`, `keyword`, `max_results` | 在目录里递归找文件 / 文件夹 |
| `creat_image` | `save_file_path`, `prompt`, `size` | 调生图 API 生成图片 |
| `look_image` | `image_path`, `prompt` | 调视觉模型看图 |
| `take_screenshot` | `save_file_path`, `left`, `top`, `width`, `height`, `all_screens` | 截屏保存成图片 |

加一个新工具需要动三处：写 `tool/xxx.py`、在 `tool_calling.json` 加一条说明、在 `work.py` 的 `tools_map` 里注册。

---

## 七、数据文件

| 文件 | 作用 | 谁写 |
|---|---|---|
| `setting.json` | 用户设置：`had_setting` `model` `base_url` `agent_able` `agent_power` `location` `temperature` `utc_offset` `auto_chat` `max_use_tool_step` `image_api` `background_image` `avatar_model` `avatar_user` `chat_model_name` `chat_user_name` `chat_model_name_color` `chat_user_name_color` | 设置向导 / 设置页 |
| `total_system_prompt.json` | 三段提示词：`personality_system_prompt` `safe_system_prompt` `work_system_prompt` | 设置向导 + `system_prompt/` |
| `tool_calling.json` | 工具说明书，一个数组，元素是 OpenAI tools 格式（14 个工具） | 手写 |
| `memory/main_memory.json` | 开机自检占位（空数组） | 首次运行 |
| `memory/conversations/<对话id>.json` | 每个对话一个记忆文件，一个**数组**，元素是消息或轮次标记 | `add_memory.py` |
| `workspaces.json` | 工作区 / 对话目录（标题、预览、当前对话） | `workspace_store.py` |
| `memory/conversations/item_memory/<对话id>.md` | 临时思考区，每个对话单独一个，`thinking` 工具读写 | 模型通过工具 |
| `background/` | 用户设的背景图（`background.<扩展名>`） | 设置 → 外观 |
| `avatar/` | 用户设的头像（`model.<扩展名>` / `user.<扩展名>`） | 设置 → 外观 |
| `use_journal.txt` | 启动日志，每次追加一行 | `write_use_journal.py` |

### 记忆是怎么分轮的

`main_memory.json` 是一个扁平数组，用一对标记把对话切成轮：

```json
[
  {"INSULATION_CMD": "以此条信息至结束提示为一轮对话"},
  {"role": "user", "content": "帮我看看 D 盘"},
  {"role": "assistant", "content": null, "tool_calls": [...]},
  {"role": "tool", "tool_call_id": "call_1", "content": "..."},
  {"role": "assistant", "content": "看完了"},
  {"INSULATION_CMD_END": "一轮结束"}
]
```

好处：**一轮的开头和结尾是明确的**。以后要做"删掉最老的几轮"，整轮砍掉即可，
不会出现"assistant 发了 tool_calls、后面的 tool 回复被切掉"这种会让 API 直接 400 的残局。

组装上下文时（`sum_message.py`）会把两个标记过滤掉，所以模型看不到它们；同时**只发送对话记忆**（`user` 和最终的 `assistant` 回复），工具调用（带 `tool_calls` 的 assistant）和工具结果（`role: "tool"`）只留在文件里不发送，省 token。

---

## 八、系统提示词的三段

| 段 | 内容 | 由谁生成 |
|---|---|---|
| 人设 | 用户写的人设 + "偏工作/偏聊天"那段 + 对应温度 | `person_system_prompt.py` |
| 安全 | 按 `agent_power` 选一套边界 + 通用总则 | `safe_system_prompt.py` |
| 工作流 | 强制五阶段：查记忆 → 拆任务 → 写计划 → 逐步执行 → 汇总输出 | `work_system_prompt.py` |

拼装时机：设置向导最后一步（`set_system_prompt`）。**顺序很重要**——它要读
`setting.json` 里的权限和用途，所以必须在那些值存好之后调用。

---

## 九、权限分级（重要）

| 等级 | 允许 | 写进提示词的说法 |
|---|---|---|
| 高 | 可读写系统盘、可改自身源码 | 最高权限，但警告别鲁莽 |
| 普通 | 只能操作系统盘之外，且不能碰自身文件 | 默认值 |
| 低 | 只读 + 上网，禁止任何创建/修改/删除 | — |

**必须说清楚的一点**：目前的权限**只写在提示词里**，是靠模型自觉遵守的，
代码层面没有拦截。也就是说，如果模型"想"越界，`write_file` 这类工具本身不会拒绝。
真要安全，得在 `tool/` 每个函数里做路径白名单校验——这是下一步的事。

---

## 十、余额查询

| 服务商 | 接口 | 说明 |
|---|---|---|
| DeepSeek | `GET /user/balance` | 普通 api_key 就行 |
| Kimi / Moonshot | `GET /v1/users/me/balance` | 普通 api_key 就行 |
| 其余 15 家 | 无公开接口 | 显示"该服务商没有公开的余额接口" |

MiniMax / Anthropic 有查询接口，但都要 **Admin Key**（另一种密钥），普通推理密钥调不通，所以没接。

---

## 十一、开发约定

取自 `development_words/编写规范.txt`，代码里基本都遵守：

- **命名**：函数 `小写_下划线`，变量 `小写_下划线`，常量 `全大写`，类名 `首字母大写`
- **提示前缀**：报错 `[!]`、提问 `[+]`、执行 `[@]`、提示 `[*]`
- **传参**：不用位置参数，一律 `参数名=值`，并且带上 `func_name`（单参数函数除外）
- **路径**：一律走 `function/get_path.py`，不手写 `Path(__file__).parent.parent`
  （否则打包成 exe 之后会指到临时目录，用户的配置就"丢"了）
- **导入**：项目内部一律绝对导入 `from function.xxx import yyy`，文件顶部三行把
  根目录加进 `sys.path`，这样每个文件单独运行也不会报 `ModuleNotFoundError`
- **弹窗**：界面之外统一 tkinter，界面之内用网页（HTML/CSS/JS）

---

## 十二、已知限制 / 待办

**功能层面**

- 记忆截断策略还比较粗：超过 200 条时只保留"最后一轮"，理想做法是保留最近 N 轮 + 一条总结
- 权限没有代码级拦截，只靠提示词（见第九节）
- `location` 固定为程序根目录（`get_app_dir()`，即 BASE_PATH）：`find_path` 和截图默认从这里找；没有按它做路径校验
- 并发：模型调用有锁串行化（一次只跑一个，同时发多条会排队），记忆文件不会被同时改写
- 桌面快捷方式、安装包还没做

**代码层面**

- `system_prompt/` 三个模块里还有 `print`，界面上看不到
- `requirements.txt` 是 **UTF-16（带 BOM）** 编码，按 UTF-8 打开会乱码；
  建议另存成 UTF-8，或者直接 `pip freeze > requirements.txt` 重新导出一次
- `main.py` 里 `load_dotenv` / `os` / `Path` 已经用不到了
