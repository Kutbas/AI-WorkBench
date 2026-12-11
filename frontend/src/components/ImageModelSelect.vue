<template>
  <el-select
    :model-value="modelValue"
    :title="modelValue"
    filterable
    allow-create
    default-first-option
    :loading="state.busy && !state.models.length"
    placeholder="选择或输入模型名"
    style="width: 100%"
    @update:model-value="emit('update:modelValue', String($event ?? ''))"
    @visible-change="onVisible"
  >
    <!-- 当前值不在名单里（手输的模型名 / 中转站已下线）：置顶显示 -->
    <el-option v-if="extra" :key="extra" :label="extra" :value="extra" class="model-opt">
      <span>{{ extra }}</span>
    </el-option>
    <el-option-group v-if="frequent.length" label="常用">
      <el-option v-for="m in frequent" :key="m.id" :label="m.id" :value="m.id" class="model-opt">
        <span>{{ m.id }}</span>
        <span class="model-side">
          <span v-if="m.use_count" class="model-count">{{ m.use_count }} 次</span>
          <el-tag v-if="m.is_new" size="small" type="success" effect="plain">新</el-tag>
        </span>
      </el-option>
    </el-option-group>
    <el-option-group :label="frequent.length ? '其他模型' : '全部模型'">
      <el-option v-for="m in others" :key="m.id" :label="m.id" :value="m.id" class="model-opt">
        <span>{{ m.id }}</span>
        <el-tag v-if="m.is_new" size="small" type="success" effect="plain">新</el-tag>
      </el-option>
    </el-option-group>
    <template #footer>
      <div class="model-foot">
        <div class="model-note" :title="state.error">
          <span>{{ countNote }}</span>
          <span v-if="timeNote" class="model-time">{{ timeNote }}</span>
        </div>
        <el-button link type="primary" size="small" :loading="state.busy" @click="load(true)">刷新</el-button>
      </div>
    </template>
  </el-select>
</template>

<script setup lang="ts">
import { computed, onMounted } from 'vue'
import type { ImageModel } from '../api'
import { useImageModels } from '../imageModels'

// 模型下拉：常用置顶，其余按"新出现的排最前"；allow-create 保留手输
const props = defineProps<{ modelValue: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const { state, load } = useImageModels()

const extra = computed(() =>
  props.modelValue && !state.models.some((m) => m.id === props.modelValue) ? props.modelValue : '',
)
const frequent = computed(() =>
  state.frequentIds.map((id) => state.models.find((m) => m.id === id)).filter((m): m is ImageModel => !!m),
)
const others = computed(() => state.models.filter((m) => !state.frequentIds.includes(m.id)))

const countNote = computed(() => {
  if (state.error) return '模型列表获取失败，可手动输入'
  if (!state.models.length) return state.busy ? '正在获取模型列表…' : '未找到生图模型，可手动输入'
  return `共 ${state.models.length} 个生图模型`
})

// 更新时间单独一行：选框较窄时也不挤
const timeNote = computed(() => {
  if (state.error || !state.models.length) return ''
  const t = new Date(state.fetchedAt)
  return Number.isNaN(t.getTime()) ? '' : `更新于 ${t.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })}`
})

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

.model-side {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.model-count {
  color: var(--el-text-color-placeholder);
  font-size: 12px;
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
