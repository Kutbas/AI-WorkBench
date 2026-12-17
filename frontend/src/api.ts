/** 后端 API 封装：token 注入、401 统一跳登录、错误信息提取。 */

const TOKEN_KEY = 'aiwb_token'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? ''
}

export function setToken(token: string): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

/** 带口令头发请求；401 统一处理（清 token、通知跳登录）后抛 ApiError */
export async function fetchAuth(path: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers)
  const token = getToken()
  if (token) headers.set('X-Auth-Token', token)
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const resp = await fetch(path, { ...options, headers })
  if (resp.status === 401) {
    // 登录接口的 401 自带"口令错误"等后端信息，优先透出
    let detail = '未授权，请先登录'
    try {
      const data = (await resp.json()) as { detail?: string }
      if (data?.detail) detail = String(data.detail)
    } catch {
      /* 非 JSON 错误体 */
    }
    setToken('')
    window.dispatchEvent(new CustomEvent('aiwb:unauthorized'))
    throw new ApiError(detail, 401)
  }
  return resp
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const resp = await fetchAuth(path, options)
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`
    try {
      const data = (await resp.json()) as { detail?: string }
      if (data?.detail) detail = String(data.detail)
    } catch {
      /* 非 JSON 错误体，保留默认信息 */
    }
    throw new ApiError(detail, resp.status)
  }
  return (await resp.json()) as T
}

/**
 * 图片预览带不了请求头，只能靠 cookie 过门禁，而 cookie 可能缺失或到期。
 * 用 token 换一个新 cookie：并发调用合并成一次请求；失败不抛
 * （调用方会重试一次，仍失败就按加载失败处理；token 本身失效时 fetchAuth 已跳登录）。
 */
let refreshInFlight: Promise<void> | null = null

export function refreshCookie(): Promise<void> {
  refreshInFlight ??= fetchAuth('/api/auth/refresh', { method: 'POST' })
    .then(() => undefined)
    .catch(() => undefined)
    .finally(() => {
      refreshInFlight = null
    })
  return refreshInFlight
}

/** 下载 /api 下的文件：带口令头取回内容再触发保存（不把口令拼进 URL，也不依赖 cookie） */
export async function downloadFile(path: string, fallbackName = 'download'): Promise<void> {
  const resp = await fetchAuth(path)
  if (!resp.ok) {
    let detail = `下载失败：HTTP ${resp.status}`
    try {
      const data = (await resp.json()) as { detail?: string }
      if (data?.detail) detail = `下载失败：${data.detail}`
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new ApiError(detail, resp.status)
  }
  const disposition = resp.headers.get('content-disposition') ?? ''
  const m = /filename\*?=(?:UTF-8''|")?([^";]+)/i.exec(disposition)
  const name = m ? decodeURIComponent(m[1]) : fallbackName
  const url = URL.createObjectURL(await resp.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  // 等浏览器接手下载后再释放
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) => request<T>(path, { method: 'PUT', body: JSON.stringify(body) }),
  postForm: <T>(path: string, form: FormData) => request<T>(path, { method: 'POST', body: form }),
}

// ---------- 类型 ----------

export interface ImageGenTask {
  name: string
  status: 'pending' | 'running' | 'done' | 'failed' | 'interrupted'
  error: string | null
  images?: { filename: string; cos_url?: string; cos_key?: string; upload_error?: string }[]
}

/** SoMark 子任务在 ImageGenTask 基础上多两个结果字段 */
export type SoMarkTask = ImageGenTask & {
  stem?: string
  stats?: Record<string, number>
  /** imagegen 任务提交时的提示词（新任务才有，历史旧任务可能缺失） */
  prompt?: string
}

export interface Job {
  id: string
  type: 'imagegen' | 'somark'
  status: 'running' | 'done' | 'partial' | 'failed' | 'interrupted'
  created_at: string
  params: Record<string, unknown>
  tasks: SoMarkTask[]
}

export interface AppConfig {
  dmxapi: { base_url: string; api_key: string }
  imagegen: {
    model: string
    size: string
    quality: string
    n: number
    output_format: string
    moderation: string
    background: string
    /** 以下为 Gemini 生图参数（GPT 生图会忽略） */
    aspect_ratio: string
    resolution: string
    /** default = 不传，用模型默认 */
    thinking_level: string
    search: boolean
  }
  cos: { secret_id: string; secret_key: string; bucket: string; region: string; prefix: string }
  access_token: string
}

/** Gemini 生图模型支持的可调项（后端按官方文档 + 实测维护） */
export interface GeminiCaps {
  aspect_ratios: string[]
  resolutions: string[]
  /** 为空表示该模型的思考等级不可调 */
  thinking_levels: string[]
  search: boolean
  background: boolean
}

export type ModelFamily = 'gpt-image' | 'gemini'

/** 中转站当前可用的生图模型（GET /api/imagegen/models），GPT 与 Gemini 两族 */
export interface ImageModel {
  id: string
  family: ModelFamily
  /** 仅 Gemini 有 */
  caps?: GeminiCaps
  /** 中转站给的 created（该中转站为固定占位值，无参考意义） */
  created?: number | null
  /** 本应用首次在列表里见到它的时间（北京时间 ISO）；不在列表内的当前值没有 */
  first_seen?: string
  /** 本族基线之后 14 天内新出现 */
  is_new: boolean
  /** 近 90 天用该模型提交的任务数与最近使用时间 */
  use_count?: number
  last_used?: string | null
}

export interface ImageModelList {
  models: ImageModel[]
  /** 常用模型：近 90 天按使用次数排（同次数按最近使用），最多 5 个 */
  frequent_ids: string[]
  /** 名单里没有的 Gemini 模型（如手输的）按这套保守取值处理 */
  gemini_defaults: GeminiCaps
  /** created=中转站给了真实时间；first_seen=本应用记录的首次出现时间 */
  ordered_by: 'created' | 'first_seen'
  fetched_at: string
  cached: boolean
}
