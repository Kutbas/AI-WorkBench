/** 生图模型列表的共享状态：模型下拉与图像生成页共用，避免各拉各的。 */
import { reactive } from 'vue'
import { api, type GeminiCaps, type ImageModel, type ImageModelList, type ModelFamily } from './api'

// 与后端 image_models.py 的 FAMILY_RULES 一致：手输的模型名也按规则归族
const FAMILY_RULES: [ModelFamily, RegExp][] = [
  ['gpt-image', /^gpt-(image|4o-image)/i],
  ['gemini', /^(gemini-[\w.-]*image|gemini-nano-banana|nano-banana)/i],
]

// 后端还没返回、或手输的 Gemini 模型名：只给官方各代都支持的保守取值
export const GEMINI_FALLBACK_CAPS: GeminiCaps = {
  aspect_ratios: ['1:1', '16:9', '9:16', '4:3', '3:4', '3:2', '2:3', '21:9', '4:5', '5:4'],
  resolutions: ['1K', '2K', '4K'],
  thinking_levels: [],
  search: false,
  background: false,
}

const state = reactive({
  models: [] as ImageModel[],
  frequentIds: [] as string[],
  geminiDefaults: GEMINI_FALLBACK_CAPS as GeminiCaps,
  fetchedAt: '',
  error: '',
  busy: false,
})
let inflight: Promise<void> | null = null

/** force=true 跳过后端缓存（下拉的"刷新"）；并发调用共用同一次请求 */
function load(force = false): Promise<void> {
  if (inflight && !force) return inflight
  state.busy = true
  inflight = (async () => {
    try {
      const res = await api.get<ImageModelList>(`/api/imagegen/models${force ? '?force=1' : ''}`)
      state.models = res.models
      state.frequentIds = res.frequent_ids ?? []
      state.geminiDefaults = res.gemini_defaults ?? GEMINI_FALLBACK_CAPS
      state.fetchedAt = res.fetched_at
      state.error = ''
    } catch (e) {
      // 保留上次拿到的列表；手输不受影响
      state.error = e instanceof Error ? e.message : '获取失败'
    } finally {
      state.busy = false
      inflight = null
    }
  })()
  return inflight
}

export function modelFamily(id: string): ModelFamily | null {
  return FAMILY_RULES.find(([, pattern]) => pattern.test(id))?.[0] ?? null
}

/** 模型所属的族与可调项：名单里的用后端给的能力表，其余按规则归族 */
export function modelMeta(id: string): { family: ModelFamily; caps: GeminiCaps } | null {
  const family = modelFamily(id)
  if (!family) return null
  return { family, caps: state.models.find((m) => m.id === id)?.caps ?? state.geminiDefaults }
}

export function useImageModels() {
  return { state, load, modelMeta }
}
