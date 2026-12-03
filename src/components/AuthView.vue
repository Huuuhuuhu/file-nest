<script setup lang="ts">
import { ref, computed } from 'vue'
import { Layers, LoaderCircle } from '@lucide/vue'
import { post } from '../api'
import type { User } from '../types'
import AvatarPicker from './AvatarPicker.vue'
import PasswordField from './PasswordField.vue'
const props = defineProps<{ initialized: boolean; setupAllowed: boolean; initialError?: string }>()
const emit = defineEmits<{ authenticated: [user: User] }>()
const signup = ref(false),
  busy = ref(false),
  error = ref(props.initialError || '')
const username = ref(''),
  password = ref(''),
  confirmation = ref(''),
  picture = ref<string>()
const registering = computed(() => signup.value || !props.initialized)
function toggle() {
  signup.value = !signup.value
  error.value = ''
  password.value = ''
  confirmation.value = ''
}
async function submit() {
  error.value = ''
  if (registering.value && password.value !== confirmation.value) {
    error.value = '两次输入的密码不一致'
    return
  }
  busy.value = true
  try {
    const result = await post(
      props.initialized ? (registering.value ? '/api/register' : '/api/login') : '/api/setup',
      {
        username: username.value,
        password: password.value,
        ...(registering.value ? { avatar: picture.value } : {}),
      },
    )
    password.value = ''
    confirmation.value = ''
    emit('authenticated', result.user)
  } catch (err: any) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="login-page">
    <div class="login-brand brand">
      <span class="brand-mark"><Layers :size="24" /></span><span>File Nest</span>
    </div>
    <main class="login-card">
      <h1>{{ registering ? '注册' : '登录' }}</h1>
      <form @submit.prevent="submit">
        <AvatarPicker v-if="registering" v-model="picture" :disabled="busy" />
        <label class="field"
          >用户名<input
            v-model="username"
            class="input"
            aria-label="用户名"
            autocomplete="username"
            autocapitalize="off"
            autocorrect="off"
            spellcheck="false"
            maxlength="32"
            required
            :disabled="busy"
        /></label>
        <PasswordField
          v-model="password"
          label="访问密码"
          :autocomplete="registering ? 'new-password' : 'current-password'"
          :disabled="busy"
        />
        <PasswordField
          v-if="registering"
          v-model="confirmation"
          label="再次输入密码"
          autocomplete="new-password"
          :disabled="busy"
        />
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
        <p v-if="!initialized && !setupAllowed" class="notice error">
          请先在服务器本地创建首个账号。
        </p>
        <button
          class="control button login-submit"
          :disabled="busy || (!initialized && !setupAllowed)"
        >
          <LoaderCircle v-if="busy" class="spin" :size="18" />{{
            busy ? '请稍候…' : registering ? '注册' : '登录'
          }}
        </button>
        <button
          v-if="initialized"
          type="button"
          class="control text-button auth-switch"
          :disabled="busy"
          @click="toggle"
        >
          {{ registering ? '已有账号，去登录' : '注册账号' }}
        </button>
      </form>
    </main>
  </div>
</template>
