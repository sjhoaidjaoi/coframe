# Phase 03.1.0 公开素材逐文件许可政策

审查日期：2026-12-03（Asia/Shanghai）

本政策只服务 CoFrame Phase 03.1 的镜头边界数据准备和内部算法研究。作品版权许可、人物肖像/隐私、平台服务条款和模型训练许可分别审查，不能互相替代。

## 1. 决定规则

每段素材只能处于以下一种状态：

| 状态 | 含义 | 数据集行为 |
| --- | --- | --- |
| `ACCEPTED` | 逐文件来源、作者、版权依据、下载方式和使用范围均可核验 | 允许下载、探测和进入正式数据清单 |
| `PENDING_REVIEW` | 版权或隐私条件仍不完整，或需要负责人另行决定 | 禁止进入训练、验证和盲测 |
| `REJECTED` | 明确不允许、权利不明或来源不合法 | 禁止下载媒体原件，只保留治理记录 |

不得因平台默认开放上传、仓库根目录存在 `LICENSE`、搜索结果可播放或文件扩展名为视频，就推定素材可进入数据集。

## 2. 版权白名单

正式公开数据集只接受以下依据：

- CC0 1.0；
- 可追溯到具体作品页的可靠 Public Domain 声明；
- CC BY 2.0、3.0、4.0。

以下依据不进入正式数据：

- CC BY-NC；
- CC BY-ND；
- All Rights Reserved；
- 来源页未明确许可；
- 转载者无法说明原作者和原许可；
- 网站条款禁止下载、长期保存或研究处理；
- 第三方影视、音乐、人物肖像或其他权利没有分离说明。

CC BY-SA 2.0/3.0/4.0 先进入 `PENDING_REVIEW`。只有负责人明确接受署名、同许可分享衍生作品及再分发义务后，才可按相应版本纳入。不得把 CC BY-SA 媒体转换成另一种容器或编码后视为不受 ShareAlike 影响。

## 3. 逐文件证据

每个候选至少保存：

- 稳定 `asset_id` 与 `source_work_id`；
- 标题、作者/发布者；
- 具体作品说明页，不以搜索结果页代替；
- 下载 URL 和来源站点；
- 许可名称、许可文本 URL、署名要求；
- 审查日期和审查理由；
- 隐私、肖像或第三方权利附注；
- 下载日期、原始文件名、字节数和 SHA-256；
- 是否修改、衍生来源及分组。

Wikimedia Commons 必须逐个访问 `File:` 说明页，读取该文件的许可模板和作者信息。平台名称、分类页或 `Commons:Licensing` 总页不能代替逐文件证据。

NASA 内容必须逐个判断：

1. 确认作品由 NASA 自身制作或页面明确标注公共领域；
2. 排除页面注明的第三方版权、联合制作限制或素材来源不明内容；
3. 记录 NASA 标识、人物使用和商业暗示限制；
4. 不把 NASA 通用媒体指南覆盖到任何第三方组件。

政府机构、博物馆、大学和公司发布的作品也按同一方法逐文件核对，不能因为域名看似官方就跳过。

## 4. Blender Open Movies

| 作品 | 官方依据 | 本次决定 |
| --- | --- | --- |
| Big Buck Bunny | [官方项目页](https://peach.blender.org/about/) | CC BY 3.0；已有合法测试编码，作为动画控制样本复用 |
| Sintel | [官方分享页](https://durian.blender.org/sharing/) | CC BY 3.0；已有官方 1080p trailer，作为动画控制样本复用 |
| Tears of Steel | [官方项目页](https://mango.blender.org/about/) | CC BY 3.0，并要求保留片尾署名；下载官方 720p 文件 |

Blender 的开放电影只作为公开动画控制数据，不能冒充团队手机实拍。若公开使用衍生结果，仍按 CC BY 3.0 完成署名和修改说明。

## 5. 公开镜头数据集的分离审查

| 候选 | 代码许可 | 标注/元数据 | 视频原件 | 本阶段决定 |
| --- | --- | --- | --- | --- |
| AutoShot / SHOT | [官方仓库](https://github.com/wentaozhu/AutoShot)报告 MIT | 仓库公开边界文件，未另行确认可再分发条款 | 第三方短视频平台采集，逐视频权利未说明 | `PENDING_REVIEW`，不下载原件 |
| ClipShots | [官方仓库](https://github.com/Tangshitao/ClipShots)报告 MIT | 仓库提供训练/测试清单和工具 | 来自 YouTube、微博，逐视频权利未随仓库说明 | `PENDING_REVIEW`，不下载原件 |
| BBC Planet Earth | 无适用开源代码许可 | 研究用边界可用论文来源追踪 | 广播版权，未发现合法公开下载和研究授权 | `REJECTED`，仅作为文献对照 |

MIT 只覆盖仓库中由作者许可的代码或文本，不自动覆盖第三方视频。若后续要纳入类似数据集，必须分别取得视频权利人许可，或只使用团队独立标注意义明确的合法素材。

## 6. 现场公共来源审查

本次配置的 18 个 Wikimedia/Blender 公开候选均在 2026-12-03 逐文件读取具体文件页或官方项目页：

- Tirana traffic lights，Lan G.，CC BY 4.0；
- Walking in City Centre of Tehran，Glimpse of Tehran，CC BY 3.0；
- The Campus Tour Experience，The University of Alabama，CC BY 3.0；
- Global Apsan Campus，U.S. Army，Public Domain；
- Maasai Market in Nairobi，The Magic Of Traveling，CC BY 3.0；
- Fish Market Tour - Maldives，Shaai Sattar，CC BY 3.0；
- HoiAnMarket，Poiana11，CC0；
- Wild and Scenic Sandy River B-roll 两段，BLM Oregon & Washington，Public Domain；
- Golf swing practice，Nesnad，CC BY 4.0；
- Beach volleyball in slow motion，Alexis Jazz，CC BY 4.0；
- Adjara2025walking-summer-forest，Vitaly Zdanevich，CC BY 4.0；
- UMGC 2026 Commencement，U.S. Navy/ANF-T，Public Domain；
- Bangkok Rot Fai Night Market，SETHLUI.com，CC BY 3.0；
- Taipei Raohe Night Market，SETHLUI.com，CC BY 3.0；
- Shengli night market walk，Saimmx，CC0；
- PortoBay Travel Guide，PortoBay，CC BY 3.0；
- Tears of Steel，Blender Foundation，CC BY 3.0。

Sharing the same `source_work_id` is used conservatively for the two Sandy River clips because they come from one recording session. A source work and all its exact or near-derived files remain in one split.

另配置 14 个 NASA Image and Video Library 文件，均在 2026-12-03 逐项核对 `nasa_id`、NASA center、日期、二级创作者字段、文件页和 `~small.mp4` 下载版本。入选件由 NASA HQ/JSC/KSC/JPL/AFRC 制作，二级创作者为空，许可依据为 NASA 自有内容公共领域。NASA 标识、人物使用、第三方组件和产品背书限制仍按 NASA Media Usage Guidelines 执行。

首批实际新增为 17 段：Tehran 街景、University of Alabama campus tour、Tears of Steel 和 14 个 NASA 文件。其余 15 个 Wikimedia 候选因 HTTP 429/`Retry-After` 未获取，不进入正式清单。

### 暂缓的 public-domain/CC 候选

`Doage - Waseda Graduation` 的版权为 CC BY 4.0，但文件页明确提示 personality rights。该文件保持 `PENDING_REVIEW`，不下载进入正式集。

VTA light rail night clips 为 CC BY-SA 4.0，因 ShareAlike 与衍生再分发义务尚未由负责人决定，保持 `PENDING_REVIEW`。

## 7. 授权、隐私和版权不是同一事项

团队自采原件使用 Phase 02 的逐文件内部研究授权。正式纳入前仍要求：

1. `OWNER_CONFIRMED_ORIGINAL`；
2. 匿名设备 ID；
3. 内部研发/测试/算法验证许可；
4. 拍摄者授权和参与者同意；
5. 未撤回、未过期；
6. 不将私人素材提交 Git 或上传第三方模型。

本次 3 个仍为 `UNKNOWN` 原件状态的文件不读取内容，不纳入统计和划分。公开素材的 CC 许可也不取消公开人物、商标、建筑作品或其他场景权利；本阶段只在本机做技术评估，不发布媒体包。

## 8. 下载和失败处置

- 先查询磁盘可用空间，再按 8 GiB 总量和 1 GiB 单文件上限控制；
- 使用 HTTPS、描述性 User-Agent、固定来源主机白名单、超时、有限重试和网站 `Retry-After`；拒绝跨允许主机的重定向；
- 已存在文件先按大小和哈希复用，不重复下载；
- 所有网络内容先写入 `.part`，经视频魔数、容器可读性、长度和 SHA-256 校验后再原子改名；
- HTML 错误页、未知类型、超限文件和不可读容器不得成为有效资产；
- HTTP 429 如实记录，不通过伪造下载成功或降低许可标准绕过；
- 原始文件保持只读；数据集派生件必须独立路径并记录来源。

本地机器可读记录位于 Git 忽略的 `.tools/phase-03-1-0-dataset/metadata/`：

```text
license_registry.json
source_registry.json
pending_license_review.json
download_results.json
```

提交到 Git 的只有本政策、公共来源配置、脱敏报告和代码。
