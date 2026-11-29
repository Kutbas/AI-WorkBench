<template>
  <el-select
    :model-value="modelValue"
    :title="modelValue"
    filterable
    allow-create
    default-first-option
    :loading="busy && !models.length"
    placeholder="选择或输入模型名"
    style="width: 100%"
    @update:model-value="emit('update:modelValue', String($event ?? ''))"
    @visible-change="onVisible"
  >
    <el-option v-for="m in options" :key="m.id" :label="m.id" :value="m.id" class="model-opt">
      <span>{{ m.id }}</span>
      <el-tag v-if="m.is_new" size="small" type="success" effect="plain">新</el-tag>
    </el-option>
    <template #footer>
      <div class="model-foot">
        <div class="model-note" :title="error">
          <span>{{ countNote }}</span>
          <span v-if="timeNote" class="model-time">{{ timeNote }}</span>
        </div>
        <el-button link type="primary" size="small" :loading="busy" @click="load(true)">刷新</el-button>
      </div>
    </template>
  </el-select>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, type ImageModel, type ImageModelList } from '../api'

// 模型下拉：列表来自中转站（GET /api/imagegen/models，新出现的排最前）；allow-create 保留手输
const props = defineProps<{ modelValue: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const models = ref<ImageModel[]>([])
const busy = ref(false)
const fetchedAt = ref('')
const error = ref('')

// 当前值不在列表里（自定义模型名 / 中转站已下线）也要能显示：置顶
const options = computed<ImageModel[]>(() => {
  const cur = props.modelValue
  return cur && !models.value.some((m) => m.id === cur) ? [{ id: cur, first_seen: '', is_new: false }, ...models.value] : models.value
})

const countNote = computed(() => {
  if (error.value) return '模型列表获取失败，可手动输入'
  if (!models.value.length) return busy.value ? '正在获取模型列表…' : '未找到 GPT 生图模型，可手动输入'
  return `共 ${models.value.length} 个 GPT 生图模型`
})

// 更新时间单独一行：选框较窄时也不挤
const timeNote = computed(() => {
  if (error.value || !models.value.length) return ''
  const t = new Date(fetchedAt.value)
  return Number.isNaN(t.getTime()) ? '' : `更新于 ${t.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })}`
})

async function load(force = false) {
  busy.value = true
  try {
    const res = await api.get<ImageModelList>(`/api/imagegen/models${force ? '?force=1' : ''}`)
    models.value = res.models
    fetchedAt.value = res.fetched_at
    error.value = ''
  } catch (e) {
    // 保留上次拿到的列表；手输不受影响
    error.value = e instanceof Error ? e.message : '获取失败'
  } finally {
    busy.value = false
  }
}

// 进入页面预取；展开时再取一次（后端有 10 分钟缓存，不会每次都打中转站）
onMounted(() => load())
function onVisible(visible: boolean) {
  if (visible) load()
}
</script>

<style scoped>
.model-opt {
  justify-content: space-between;
  gap: 8px;
}

.model-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.model-note {
  display: flex;
  flex-direction: column;
  min-width: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 18px;
}

.model-time {
  color: var(--el-text-color-placeholder);
}
</style>
