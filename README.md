# 问灯 · Wendeng AI Tutor

**让学生把课堂上没来得及问完的问题，接着问下去。**

问灯是一个开源的 AI 课堂助手。学生可以拿着自己的想法和课件追问，动手改变模型，再把最想讨论的那一轮问答分享给老师。

[快速开始](#快速开始) · [使用指南](docs/usage.md) · [教学设计](teaching/PHILOSOPHY.md) · [GitHub](https://github.com/s3025270450-cyber/wendeng-ai-tutor) · [Gitee](https://gitee.com/sxy_Home/wendeng-ai-tutor) · [AGPL-3.0](LICENSE)

> “老师说甲烷是正四面体。可如果把四个氢摆成正方形，四个位置也一样啊。为什么不行？”

这个学生已经想对了一步。**只比较四个位置是否等价，确实分不出这两种构型。** 如果再讲一遍“甲烷是正四面体”，他的问题还在。

问灯想做的，是把这个想法留在桌面上，让学生亲手试一试。先固定一根碳氢键，再依次选另外三根。每换一次，夹角会变吗？

| 正四面体 | 平面正方形假设 |
| --- | --- |
| ![甲烷正四面体模型，选中第 1 和第 2 根键，夹角约 109.47 度](docs/images/methane-tetrahedron.png) | ![切换到平面假设，选中第 1 和第 3 根键，夹角为 180 度](docs/images/methane-square.png) |
| 任意两根键的夹角都约为 109.47°。 | 相邻为 90°，相对为 180°。 |

现在可以追问了。**如果把两个氢换成氯，哪种构型会有两种不同的放法？** 平面正方形能分出相邻和相对，正四面体的任意两个顶点都等价。实验中只观察到一种二氯甲烷，恰好能区分这两个假设。

上图来自问灯 0.7.2 的本机演示。你也可以看看 [学生看到的完整回答](docs/images/student.png) 和 [学生主动分享后，老师看到的页面](docs/images/teacher.png)。

## 快速开始

仓库已包含构建好的网页。试用只需 **Python 3.13**，无需安装 Node.js、配置 PostgreSQL 或申请模型密钥。首次安装依赖需要联网。

**Windows** 下可以直接下载并解压仓库，双击 `start.bat`。脚本会在首次运行时创建虚拟环境、安装依赖并打开浏览器。也可以在 PowerShell 中运行以下命令。

```powershell
git clone https://github.com/s3025270450-cyber/wendeng-ai-tutor.git
cd wendeng-ai-tutor
.\start.bat
```

**macOS / Linux** 下安装 Python 3.13 后运行以下命令。

```bash
git clone https://github.com/s3025270450-cyber/wendeng-ai-tutor.git
cd wendeng-ai-tutor
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

也可将克隆地址换成 `https://gitee.com/sxy_Home/wendeng-ai-tutor.git`。浏览器未自动打开时，访问 [http://127.0.0.1:8765](http://127.0.0.1:8765)。在终端按 `Ctrl+C` 停止服务。

### 第一次打开，试试这四步

1. **先提问。** 进入「甲烷的结构与性质」，新建会话，选择「引导我思考」，发送「为什么甲烷是正四面体？」。
2. **先猜，再验证。** 拖动模型，预判不同键对的夹角。点「显示读数」，切换「平面假设」，选「1 与 3」。点「带着参数提问」，观察输入框里多了哪些信息。
3. **保留两条思路。** 在回答下点「从这里分支」。一条线继续比较键角，另一条线讨论取代位置。两边共享分叉前的上下文，之后各自继续。
4. **换到老师一侧。** 在一条回答下点「分享给老师」并确认。切换到陈老师，查看本课提问分布，给这条问答添加批注。切回学生，在原对话里读到批注。

本机演示使用虚构身份和预设回答，适合体验流程。想试自己的问题或识别图片，请按下文接入模型。

## 问灯能做什么

| 你遇到的情况 | 可以怎么用 |
| --- | --- |
| “老师讲到一半，我就跟不上了。” | 先说出还记得的一步。每轮可选「自动」「只提示一步」「引导我思考」或「直接讲解」。 |
| “这张图里的虚线是什么意思？” | 在课堂资料中找到原页，确认后带图提问。回答里的页码可以点回去核对。 |
| “我想知道学生到底卡在哪儿。” | 教师体验页按主题汇总提问人数。只有学生主动分享的问答才在报告里展示原文。 |
| “昨天读到《资本论》这一段，今天想接着读。” | 在个人空间把多张截图合成一份资料，继续补页、校对、搜索和加书签。可选开启「学习回顾」，从旧问题回到原对话。 |

**问过一个问题，不代表已经掌握，也不代表没有掌握。** 学习回顾只为开启后允许记录的新问题建立索引，不给知识点打掌握分。它和手动保存的「学习记忆」相互独立。

## 选择运行方式

| | 本机课堂演示 | 个人账号服务 |
| --- | --- | --- |
| 入口 | `start.bat` 或 `run.py` | `server.py` 的账号模式 |
| 存储 | 默认 SQLite | PostgreSQL |
| 可以体验 | 虚拟师生、课堂资料、会话分支、学习偏好、互动演示与教师批注 | 免码访客、注册登录、个人资料库、多图补页、书签、学习回顾、额度管理 |
| 使用范围 | 单机体验教学流程，可自由切换身份 | 需要独立配置数据库、会话密钥、初始管理员及 HTTPS。普通账号没有教师管理权限 |

公开仓库包含账号服务源码，未包含线上运维脚本。仅更换数据库连接不会开启账号模式。实现入口见 [服务启动](server.py)、[账号与会话](accounts.py)、[数据隔离与额度](hubdb.py) 和 [资料库与回顾](study.py)。

### 可选接入 DeepSeek

在项目根目录将 `.env.example` 复制为 `.env`。如果文件已存在，直接编辑，保留其他配置。将自己的密钥填在等号后面，不加 `Bearer` 前缀。

```dotenv
DEEPSEEK_API_KEY=
```

下一次提问会重新读取配置。文件和同名环境变量都没有提供密钥时，使用内置示例。真实调用会消耗模型额度，问答规划、回复、识别和演示可能分别发起请求。详见 [DeepSeek API 文档](https://api-docs.deepseek.com/)。

### 试用时的数据边界

- **本机数据。** 默认保存在 `data/wendeng.db`，包括问答、上传的原件和已保存的校对文字。请勿提交数据库、密钥、日志或真实学生材料。
- **发送给模型的内容。** 在线答疑可能发送本轮问题、相关分支历史、允许读取的偏好和资料片段。上传文件本身不触发模型请求。识别原页或确认带图提问时，会发送对应图片。仅有文字引用不代表模型看过原图。
- **课堂试用。** 本机身份可以切换，请勿将 8765 端口直接暴露到公网。请用虚构数据体验。正式进入学校前，还需落实身份授权、数据留存和删除流程。重要结论、公式与识别结果请对照原文核实。

## 从哪里读代码

想知道问灯为什么这次只提示一步、下次却直接讲解，可以从一条提问往下看。

| 环节 | 入口 |
| --- | --- |
| 收到问题，找到当前会话与分支 | [app.py](app.py) · [storage.py](storage.py) |
| 追踪学生原本在问什么，选择相关资料 | [lesson_flow.py](lesson_flow.py) · [reader.py](reader.py) |
| 组织教学计划与回复，载入教学策略 | [agent.py](agent.py) · [pedagogy.py](pedagogy.py) · [教学策略维护指南](teaching/README.md) |
| 计算学科模型、校验场景并绘制 | [science.py](science.py) · [scenes.py](scenes.py) · [前端播放器](ui/src/studio/Player.vue) |
| 查看为什么选了这段资料、这次用了哪种策略 | [教学决策复盘](docs/usage.md#开发者复盘) · [diagnostics.py](diagnostics.py) |

### 开发与测试

后端使用 FastAPI、SQLAlchemy 和 LangGraph。安装上述 Python 依赖后，在仓库根目录运行公开版测试。 `tests/test_release.py` 依赖未随仓库发布的内部部署工具，以下命令会跳过该文件。

```bash
python -m pytest -q --ignore=tests/test_release.py
```

请先激活项目虚拟环境，或将 `python` 换成虚拟环境里的解释器。修改前端时，建议使用 Node.js 24。在仓库根目录运行以下命令，Windows PowerShell 可将 `npm` 换成 `npm.cmd`。

```bash
npm --prefix ui ci
npm --prefix ui test
npm --prefix ui run build
```

前端使用 Vue 3、TypeScript、Vite 和 KaTeX。构建结果写入 `ui/dist`。浏览器测试和真机验收见 [跨设备测试基线](docs/跨设备测试基线.md)。

## 参与问灯

最有帮助的反馈，是**哪一句回答让你觉得，问灯没听懂你在问什么**。欢迎在 [GitHub Issues](https://github.com/s3025270450-cyber/wendeng-ai-tutor/issues) 或 [Gitee Issues](https://gitee.com/sxy_Home/wendeng-ai-tutor/issues) 留下一个去掉个人信息的例子。

```text
我原来是这样想的……
我问的是……
问灯在哪一步偏离了我的意思……
如果只追问一句，我希望它问……
```

老师可以参考 [教师试用卡](docs/问灯教师试用卡.md) 和 [化学答疑评审指南](docs/化学答疑评审指南.md)。开发者可以从 [教学案例](teaching/evaluations/teaching_cases.json) 入手，提交修复时附一个能复现问题的测试。请勿在公开讨论中贴出密钥、真实学生对话或未获授权的课件。

## 许可证

问灯以 [GNU Affero General Public License v3.0](LICENSE)（AGPL-3.0）发布，允许商业使用。若你修改本程序并让用户通过网络与修改版交互，须向这些用户显著提供免费获取该版本对应源码的途径。分发及其他条件以许可证全文为准。

随前端构建分发的第三方组件及字体适用各自的许可，详见 [第三方声明](THIRD_PARTY_NOTICES.txt)。
