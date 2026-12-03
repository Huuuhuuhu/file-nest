<script setup lang="ts">
import { ref, computed } from 'vue'
import Avatar from './Avatar.vue'
const props = defineProps<{ current?: string; disabled?: boolean }>()
const value = defineModel<string | undefined>()
const input = ref<HTMLInputElement>()
const error = ref('')
const loading = ref(false)
const preview = computed(() => (value.value === undefined ? props.current : value.value))
async function pick(event: Event) {
  const field = event.target as HTMLInputElement
  const file = field.files?.[0]
  field.value = ''
  if (!file) return
  error.value = ''
  if (
    !['image/png', 'image/jpeg', 'image/webp', 'image/gif'].includes(file.type) ||
    file.size > 2 * 1024 * 1024
  ) {
    error.value = '请选择不超过 2 MB 的 PNG、JPEG、WebP 或 GIF 图片'
    return
  }
  loading.value = true
  try {
    value.value = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = reject
      reader.readAsDataURL(file)
    })
  } catch {
    error.value = '无法读取这张图片，请重新选择'
  } finally {
    loading.value = false
  }
}
</script>
<template>
  <div class="avatar-picker">
    <button
      type="button"
      class="control avatar-edit"
      aria-label="选择头像"
      :disabled="disabled || loading"
      @click="input?.click()"
    >
      <Avatar :src="preview" large />
    </button>
    <div class="avatar-picker-actions">
      <button
        type="button"
        class="control text-button"
        :disabled="disabled || loading"
        @click="input?.click()"
      >
        {{ loading ? '正在读取…' : '上传头像' }}
      </button>
      <button
        v-if="preview"
        type="button"
        class="control text-button muted"
        :disabled="disabled || loading"
        @click="value = ''"
      >
        移除
      </button>
    </div>
    <input
      ref="input"
      hidden
      type="file"
      accept="image/png,image/jpeg,image/webp,image/gif"
      aria-label="头像选择器"
      :disabled="disabled || loading"
      @change="pick"
    />
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  </div>
</template>
