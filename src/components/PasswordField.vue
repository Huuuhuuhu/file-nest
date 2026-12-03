<script setup lang="ts">
import { ref } from 'vue'
import { Eye, EyeOff } from '@lucide/vue'
withDefaults(defineProps<{ label: string; autocomplete?: string; disabled?: boolean }>(), {
  autocomplete: 'current-password',
})
const value = defineModel<string>()
const show = ref(false)
</script>
<template>
  <label class="field"
    >{{ label }}
    <div class="password-field">
      <input
        v-model="value"
        :type="show ? 'text' : 'password'"
        :autocomplete="autocomplete"
        autocapitalize="off"
        autocorrect="off"
        spellcheck="false"
        :aria-label="label"
        :disabled="disabled"
        required
      />
      <button
        type="button"
        class="control icon-button"
        :aria-label="show ? '隐藏' + label : '显示' + label"
        @click="show = !show"
      >
        <EyeOff v-if="show" :size="18" /><Eye v-else :size="18" />
      </button></div
  ></label>
</template>
