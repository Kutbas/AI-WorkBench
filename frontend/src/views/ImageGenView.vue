<template>
  <div class="page-card">
    <div class="page-head">
      <h3>图像生成</h3>
      <span class="hint">DMXAPI · 提示词原文直传 · 生成后自动上传图床</span>
    </div>

    <!-- 提示词卡片 -->
    <div v-for="(card, i) in cards" :key="i" class="prompt-card">
      <div class="prompt-head">
        <el-input v-model="card.name" placeholder="任务名（可选，用于文件名）" size="small" class="name-input" />
        <span class="index mono">#{{ i + 1 }}</span>
        <el-button
          v-if="cards.length > 1"
          :icon="Delete"
          circle
          size="small"
          title="删除此提示词"
          @click="cards.splice(i, 1)"
        />
      </div>
      <el-input v-model="card.prompt" type="textarea" :rows="6" placeholder="提示词（支持 Mermaid 草稿等长文本，原文直传）" />
    </div>
    <el-button type="primary" plain :icon="Plus" @click="cards.push({ name: '', prompt: '' })">再加一个提示词</el-button>

    <!-- 生成参数 -->
    <el-divider content-position="left">生成参数</el-divider>
    <el-form label-width="90px" class="params-form">
      <el-row :gutter="16">
        <el-col :span="8">
          <el-form-item label="模型" label-width="64px">
            <ImageModelSelect v-model="params.model" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item :label="isGemini ? '比例' : '尺寸'" label-width="64px">
            <el-select v-if="isGemini" v-model="params.aspect_ratio" style="width: 100%">
              <el-option v-for="r in caps.aspect_ratios" :key="r" :label="ratioLabel(r)" :value="r" />
            </el-select>
            <el-select v-else v-model="params.size" filterable allow-create default-first-option style="width: 100%">
              <el-option label="2048x1152（16:9 横幅）" value="2048x1152" />
              <el-option label="1024x1024（1:1 方形）" value="1024x1024" />
              <el-option label="1152x2048（9:16 竖版）" value="1152x2048" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="4">
          <el-form-item :label="isGemini ? '分辨率' : '质量'" label-width="64px">
            <el-select v-if="isGemini" v-model="params.resolution" style="width: 100%">
              <el-option v-for="s in caps.resolutions" :key="s" :label="s" :value="s" />
            </el-select>
            <el-select v-else v-model="params.quality" style="width: 100%">
              <el-option v-for="q in ['high', 'medium', 'low']" :key="q" :label="q" :value="q" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="4">
          <el-form-item label="张数 n" label-width="64px">
            <!-- 按钮放右侧上下排：两侧各 32px 会把数字挤没 -->
            <el-input-number v-model="params.n" :min="1" :max="4" controls-position="right" style="width: 100%" />
          </el-form-item>
        </el-col>
      </el-row>
      <el-collapse class="advanced">
        <el-collapse-item title="高级参数" name="adv">
          <el-row :gutter="16">
            <!-- 高级参数随模型族变化：Gemini 的可调项由后端给的能力表决定，模型不支持的项不显示 -->
            <template v-if="isGemini">
              <el-col v-if="caps.thinking_levels.length" :span="8">
                <el-form-item label="思考等级">
                  <el-select v-model="params.thinking_level" style="width: 100%">
                    <el-option
                      v-for="t in ['default', ...caps.thinking_levels]"
                      :key="t"
                      :label="t === 'default' ? '模型默认' : t"
                      :value="t"
                    />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col v-if="caps.search" :span="8">
                <el-form-item label="联网搜索">
                  <el-switch v-model="params.search" />
                </el-form-item>
              </el-col>
              <el-col v-if="caps.background" :span="8">
                <el-form-item label="background">
                  <el-select v-model="params.background" style="width: 100%">
                    <el-option v-for="b in ['auto', 'transparent', 'opaque']" :key="b" :label="b" :value="b" />
                  </el-select>
                </el-form-item>
              </el-col>
            </template>
            <template v-else>
              <el-col :span="8">
                <el-form-item label="格式">
                  <el-select v-model="params.output_format" style="width: 100%">
                    <el-option v-for="f in ['png', 'jpeg', 'webp']" :key="f" :label="f" :value="f" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="moderation">
                  <el-select v-model="params.moderation" style="width: 100%">
                    <el-option v-for="m in ['low', 'auto']" :key="m" :label="m" :value="m" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="background">
                  <el-select v-model="params.background" style="width: 100%">
                    <el-option v-for="b in ['auto', 'transparent', 'opaque']" :key="b" :label="b" :value="b" />
                  </el-select>
                </el-form-item>
              </el-col>
            </template>
            <el-col :span="8">
              <el-form-item label="复制格式">
                <el-select v-model="linkFormat" style="width: 100%">
                  <el-option v-for="f in LINK_FORMATS" :key="f.value" :label="f.label" :value="f.value" />
                </el-select>
              </el-form-item>
            </el-col>
          </el-row>
        </el-collapse-item>
      </el-collapse>
      <el-button type="primary" size="large" :loading="submitting" @click="submit">
        开始生成（{{ cards.length }} 个提示词）
      </el-button>
    </el-form>

    <!-- 当前任务详情 -->
    <template v-if="job">
      <el-divider content-position="left">
        任务 {{ job.id }}
        <el-tag :type="statusTag(job.status)" size="small">{{ job.status }}</el-tag>
      </el-divider>
      <div v-for="(t, i) in job.tasks" :key="i" class="task-block">
        <div class="task-head">
          <b>{{ t.name }}</b>
          <el-tag :type="statusTag(t.status)" size="small">{{ t.status }}</el-tag>
          <span v-if="t.error" class="err">{{ t.error }}</span>
        </div>
        <el-collapse class="prompt-view">
          <el-collapse-item name="prompt">
            <template #title>
              <span>提示词</span>
              <span v-if="t.prompt" class="prompt-ops">
                <el-button link type="primary" size="small" @click.stop="copyPrompt(t.prompt)">复制提示词</el-button>
                <el-button link type="success" size="small" @click.stop="reuseTask(t)">复用</el-button>
              </span>
              <span v-else class="no-prompt">（此任务创建于功能上线前，未记录提示词）</span>
            </template>
            <pre v-if="t.prompt" class="result-view mono prompt-pre">{{ t.prompt }}</pre>
          </el-collapse-item>
        </el-collapse>
        <div class="img-grid">
          <div v-for="(img, ii) in t.images ?? []" :key="img.filename" class="img-cell">
            <!-- 预览靠 cookie 过门禁；cookie 失效时 onImgError 先换新 cookie 再重试一次。
                 重试靠换 key 重建组件：懒加载模式下只改 src，组件会先用旧地址多发一次请求 -->
            <el-image
              :key="imgRetry[img.filename] ?? 0"
              :src="imgUrl(img.filename)"
              :preview-src-list="[imgUrl(img.filename)]"
              fit="contain"
              lazy
              @error="onImgError(img.filename)"
            />
            <div class="img-ops">
              <el-button link type="primary" size="small" @click="copyImage(t, img, ii)">复制{{ formatLabel }}</el-button>
              <el-button link type="primary" size="small" @click="downloadImage(img.filename)">下载</el-button>
              <el-button
                v-if="img.upload_error"
                link
                type="warning"
                size="small"
                :loading="reuploading === img.filename"
                :title="img.upload_error"
                @click="doReupload(img.filename)"
              >
                重传图床
              </el-button>
            </div>
            <div v-if="img.upload_error" class="upload-err mono">{{ img.upload_error }}</div>
          </div>
        </div>
      </div>
    </template>

    <!-- 历史 -->
    <el-divider content-position="left">
      历史任务
      <el-button link type="primary" size="small" style="margin-left: 8px" @click="refreshHistory">刷新</el-button>
    </el-divider>
    <el-table :data="history" size="small" @row-click="loadJob">
      <el-table-column label="时间" width="170">
        <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column prop="id" label="任务 ID" width="240" class-name="mono" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusTag(row.status)" size="small">{{ row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="子任务">
        <template #default="{ row }">
          {{ row.tasks.map((t: SoMarkTask) => t.status).join(' / ') }}
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup lang="ts">
import { Delete, Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onActivated, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { api, downloadFile, refreshCookie, type AppConfig, type Job, type SoMarkTask } from '../api'
import ImageModelSelect from '../components/ImageModelSelect.vue'
import { GEMINI_FALLBACK_CAPS, useImageModels } from '../imageModels'

interface PromptCard {
  name: string
  prompt: string
}

const cards = reactive<PromptCard[]>([{ name: '', prompt: '' }])

const params = reactive({
  model: 'gpt-image-2.5-sunburst-ssvip',
  size: '2048x1152',
  quality: 'high',
  n: 1,
  output_format: 'png',
  moderation: 'low',
  background: 'auto',
  // Gemini 生图参数（GPT 生图会忽略）
  aspect_ratio: '16:9',
  resolution: '1K',
  thinking_level: 'default',
  search: false,
})

// 参数区随所选模型的族切换：GPT 用尺寸/质量，Gemini 用比例/分辨率
const { load: loadModels, modelMeta } = useImageModels()
const isGemini = computed(() => modelMeta(params.model)?.family === 'gemini')
const caps = computed(() => modelMeta(params.model)?.caps ?? GEMINI_FALLBACK_CAPS)

const RATIO_HINTS: Record<string, string> = {
  '1:1': '方形',
  '16:9': '横屏',
  '9:16': '竖屏',
  '21:9': '超宽',
  '4:3': '横向',
  '3:4': '纵向',
  '1:4': '长竖条',
  '4:1': '长横条',
  '1:8': '极长竖条',
  '8:1': '极长横条',
}

function ratioLabel(ratio: string): string {
  return RATIO_HINTS[ratio] ? `${ratio}（${RATIO_HINTS[ratio]}）` : ratio
}

// 所选模型不支持的取值回落到支持的第一项（比例尽量保持 16:9）
function clampToCaps() {
  if (!isGemini.value) return
  const c = caps.value
  if (!c.aspect_ratios.includes(params.aspect_ratio)) {
    params.aspect_ratio = c.aspect_ratios.includes('16:9') ? '16:9' : c.aspect_ratios[0]
  }
  if (!c.resolutions.includes(params.resolution)) params.resolution = c.resolutions[0]
  if (params.thinking_level !== 'default' && !c.thinking_levels.includes(params.thinking_level)) {
    params.thinking_level = 'default'
  }
}

watch(caps, clampToCaps)

const submitting = ref(false)
const job = ref<Job | null>(null)
const history = ref<Job[]>([])
const reuploading = ref('')
let timer: number | undefined

/** ISO 时间（带时区）转浏览器本地时间显示；旧 naive 值按北京时间解析 */
function fmtTime(iso: string): string {
  if (!iso) return ''
  const d = new Date(/[zZ]|[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}+08:00`)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('zh-CN', { hour12: false })
}

function statusTag(s: string): 'success' | 'info' | 'warning' | 'danger' | 'primary' {
  if (s === 'done') return 'success'
  if (s === 'running') return 'primary'
  if (s === 'pending') return 'info'
  if (s === 'interrupted') return 'warning'
  return 'danger'
}

// 图片预览靠 cookie 过门禁（<img> 带不了请求头）。cookie 失效时加载会 401：
// 用 token 换新 cookie，再重建组件重试一次。刚重试过仍失败就不再循环，保持 el-image 的加载失败态
const RETRY_COOLDOWN = 60_000
const imgRetry = reactive<Record<string, number>>({})
const retrying = new Set<string>()

function imgUrl(filename: string): string {
  const base = `/api/files/images/${encodeURIComponent(filename)}`
  // 重试时换个地址：不与上一次失败的请求共用缓存
  return imgRetry[filename] ? `${base}?r=${imgRetry[filename]}` : base
}

async function onImgError(filename: string) {
  if (retrying.has(filename) || Date.now() - (imgRetry[filename] ?? 0) < RETRY_COOLDOWN) return
  retrying.add(filename)
  try {
    await refreshCookie()
    // 等 cookie 到位再触发重试，否则照样 401
    imgRetry[filename] = Date.now()
  } finally {
    retrying.delete(filename)
  }
}

async function downloadImage(filename: string) {
  try {
    await downloadFile(imgUrl(filename), filename)
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '下载失败')
  }
}

// ---------- 图床链接多格式复制 ----------

type LinkFormat = 'url' | 'markdown' | 'html' | 'ubb'

const LINK_FORMATS: { value: LinkFormat; label: string }[] = [
  { value: 'url', label: 'URL（纯链接）' },
  { value: 'markdown', label: 'Markdown' },
  { value: 'html', label: 'HTML' },
  { value: 'ubb', label: 'UBB' },
]

const LINK_FORMAT_KEY = 'aiwb_link_format'

function loadLinkFormat(): LinkFormat {
  const saved = localStorage.getItem(LINK_FORMAT_KEY)
  return LINK_FORMATS.some((f) => f.value === saved) ? (saved as LinkFormat) : 'url'
}

const linkFormat = ref<LinkFormat>(loadLinkFormat())
watch(linkFormat, (v) => localStorage.setItem(LINK_FORMAT_KEY, v))

const formatLabel = computed(() => LINK_FORMATS.find((f) => f.value === linkFormat.value)?.label.split('（')[0] ?? '')

function escapeHtml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

function formatLink(url: string, alt: string): string {
  switch (linkFormat.value) {
    case 'markdown':
      return `![${alt}](${url})`
    case 'html':
      return `<img src="${url}" alt="${escapeHtml(alt)}" />`
    case 'ubb':
      return `[img]${url}[/img]`
    default:
      return url
  }
}

async function copyImage(task: { name: string; images?: unknown[] }, img: { cos_url?: string }, imgIdx: number) {
  const url = img.cos_url
  if (!url) {
    ElMessage.warning('该图片尚未上传图床（可先点"重传图床"）')
    return
  }
  // 多图（n>1）时 alt 加序号区分
  const alt = (task.images?.length ?? 1) > 1 ? `${task.name}-${imgIdx + 1}` : task.name
  const text = formatLink(url, alt)
  await navigator.clipboard.writeText(text)
  ElMessage.success({ message: `已复制：${text.length > 60 ? text.slice(0, 60) + '…' : text}`, duration: 3000 })
}

// ---------- 历史任务提示词：复制 / 复用回填 ----------

async function copyPrompt(prompt: string) {
  await navigator.clipboard.writeText(prompt)
  ElMessage.success('提示词已复制')
}

function reuseTask(t: SoMarkTask) {
  // 优先填第一张空白卡，否则追加新卡
  const empty = cards.find((c) => !c.prompt.trim() && !c.name.trim())
  if (empty) {
    empty.name = t.name
    empty.prompt = t.prompt ?? ''
  } else {
    cards.push({ name: t.name, prompt: t.prompt ?? '' })
  }
  ElMessage.success('已回填到提示词卡片区，可直接修改后重新生成')
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

// 参数默认值跟随设置页。记住上次应用的默认值：之后设置页改了默认值时，
// 页面上没被手动改过的参数跟着更新，手动改过的保留
let appliedDefaults: Record<string, unknown> = {}

function applyDefaults(defaults: Record<string, unknown>) {
  const picked: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(defaults)) {
    if (k in params && (!(k in appliedDefaults) || params[k as keyof typeof params] === appliedDefaults[k])) picked[k] = v
  }
  Object.assign(params, picked)
  appliedDefaults = { ...defaults }
  clampToCaps()
}

onMounted(async () => {
  await loadModels() // 先拿到能力表，再套默认值，避免被保守的默认能力表改掉
  try {
    applyDefaults((await api.get<AppConfig>('/api/settings')).imagegen)
  } catch {
    /* 设置读取失败就用内置默认 */
  }
  await refreshHistory()
})

// 从别的面板切回来：页面被 keep-alive 缓存、不会重新挂载，这里刷新历史并同步设置页改过的默认值
onActivated(async () => {
  refreshHistory()
  await loadModels()
  try {
    applyDefaults((await api.get<AppConfig>('/api/settings')).imagegen)
  } catch {
    /* 忽略 */
  }
})

onBeforeUnmount(stopPolling)

async function refreshHistory() {
  try {
    history.value = await api.get<Job[]>('/api/imagegen/jobs')
  } catch {
    /* 忽略历史加载失败 */
  }
}

async function submit() {
  const valid = cards.filter((c) => c.prompt.trim())
  if (!valid.length) {
    ElMessage.warning('请至少填写一个提示词')
    return
  }
  submitting.value = true
  try {
    const res = await api.post<{ job_id: string }>('/api/imagegen/jobs', {
      tasks: valid.map((c) => ({ name: c.name, prompt: c.prompt })),
      params: { ...params },
    })
    job.value = await api.get<Job>(`/api/imagegen/jobs/${res.job_id}`)
    startPolling(res.job_id)
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '提交失败')
  } finally {
    submitting.value = false
  }
}

function startPolling(id: string) {
  stopPolling()
  timer = window.setInterval(async () => {
    try {
      const j = await api.get<Job>(`/api/imagegen/jobs/${id}`)
      job.value = j
      if (j.status !== 'running') {
        stopPolling()
        refreshHistory()
      }
    } catch {
      stopPolling()
    }
  }, 2000)
}

function stopPolling() {
  if (timer) {
    window.clearInterval(timer)
    timer = undefined
  }
}

async function loadJob(row: Job) {
  stopPolling()
  try {
    job.value = await api.get<Job>(`/api/imagegen/jobs/${row.id}`)
    if (job.value.status === 'running') startPolling(row.id)
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '加载失败')
  }
}

async function doReupload(filename: string) {
  reuploading.value = filename
  try {
    const res = await api.post<{ cos_url: string }>(`/api/imagegen/images/${encodeURIComponent(filename)}/reupload`)
    ElMessage.success(`已上传：${res.cos_url}`)
    if (job.value) {
      for (const t of job.value.tasks) {
        for (const img of t.images ?? []) {
          if (img.filename === filename) {
            img.cos_url = res.cos_url
            delete img.upload_error
          }
        }
      }
    }
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '重传失败')
  } finally {
    reuploading.value = ''
  }
}
</script>

<style scoped>
.page-head {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 8px;
}

.page-head h3 {
  margin: 0;
}

.hint {
  color: #909399;
  font-size: 12px;
}

.prompt-card {
  border: 1px solid #ebeef5;
  border-radius: 8px;
  padding: 12px;
  margin-bottom: 12px;
  background: #fafbfc;
}

.prompt-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.name-input {
  width: 240px;
}

.index {
  color: #909399;
}

.task-block {
  margin-bottom: 16px;
}

.task-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.prompt-view {
  margin-bottom: 10px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  background: #fafbfc;
}

.prompt-view :deep(.el-collapse-item__header) {
  padding: 0 10px;
  background: transparent;
  border-bottom: none;
}

.prompt-view :deep(.el-collapse-item__wrap) {
  background: transparent;
}

.prompt-view :deep(.el-collapse-item__content) {
  padding: 0 10px 10px;
}

.prompt-ops {
  margin-left: auto;
  margin-right: 6px;
}

.no-prompt {
  color: #c0c4cc;
  font-size: 12px;
  margin-left: 8px;
}

.prompt-pre {
  max-height: 240px;
  margin: 0;
}

.err {
  color: var(--el-color-danger);
  font-size: 12px;
}

.img-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.img-cell {
  width: 320px;
}

.img-cell .el-image {
  width: 100%;
  height: 200px;
  border-radius: 6px;
  border: 1px solid #ebeef5;
  background: #fff;
}

.img-ops {
  display: flex;
  gap: 4px;
  align-items: center;
}

.upload-err {
  color: var(--el-color-warning);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
