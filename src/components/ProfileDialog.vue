<script setup lang="ts">
import { ref, computed } from 'vue'
import { LoaderCircle } from '@lucide/vue'
import type { User } from '../types'
import { api, post } from '../api'
import Modal from './Modal.vue'
import AvatarPicker from './AvatarPicker.vue'
import PasswordField from './PasswordField.vue'
const props = defineProps<{ user: User }>()
const emit = defineEmits<{ close: []; saved: [user: User, message: string] }>()
const mode = ref('profile'),
  name = ref(props.user.username),
  picture = ref<string>()
const currentPassword = ref(''),
  password = ref(''),
  confirmation = ref('')
const busy = ref(false),
  error = ref('')
const avatarURL = computed(() =>
  props.user.avatar ? `/api/me/avatar?v=${props.user.id}-${props.user.updated}` : undefined,
)
function switchMode(value: string) {
  mode.value = value
  error.value = ''
}
async function save() {
  error.value = ''
  if (mode.value === 'password' && password.value !== confirmation.value) {
    error.value = '两次输入的密码不一致'
    return
  }
  busy.value = true
  try {
    if (mode.value === 'profile') {
      const user = await api<User>('/api/me', {
        method: 'PUT',
        body: JSON.stringify({ username: name.value, avatar: picture.value }),
      })
      emit('saved', user, '已保存')
    } else {
      const result = await post('/api/me/password', {
        currentPassword: currentPassword.value,
        password: password.value,
      })
      emit('saved', result.user, '密码已修改，其他登录已退出')
    }
  } catch (err: any) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Modal title="账号" :busy="busy" @close="emit('close')">
    <form @submit.prevent="save">
      <div class="modal-body profile-body">
        <div class="profile-tabs" aria-label="账号设置">
          <button
            class="control"
            type="button"
            :class="{ active: mode === 'profile' }"
            :disabled="busy"
            @click="switchMode('profile')"
          >
            个人资料</button
          ><button
            class="control"
            type="button"
            :class="{ active: mode === 'password' }"
            :disabled="busy"
            @click="switchMode('password')"
          >
            修改密码
          </button>
        </div>
        <template v-if="mode === 'profile'">
          <AvatarPicker v-model="picture" :current="avatarURL" :disabled="busy" />
          <label class="field"
            >用户名<input
              v-model="name"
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
        </template>
        <template v-else>
          <PasswordField v-model="currentPassword" label="当前密码" :disabled="busy" />
          <PasswordField
            v-model="password"
            label="新密码"
            autocomplete="new-password"
            :disabled="busy"
          />
          <PasswordField
            v-model="confirmation"
            label="再次输入密码"
            autocomplete="new-password"
            :disabled="busy"
          />
        </template>
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      </div>
      <footer class="modal-footer">
        <button
          type="button"
          class="control button secondary"
          :disabled="busy"
          @click="emit('close')"
        >
          取消</button
        ><button class="control button" :disabled="busy">
          <LoaderCircle v-if="busy" class="spin" :size="16" />保存
        </button>
      </footer>
    </form>
  </Modal>
</template>
