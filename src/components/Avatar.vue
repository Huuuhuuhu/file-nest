<script setup lang="ts">
import { UserRound } from '@lucide/vue'
defineProps<{ src?: string; large?: boolean }>()
</script>
<template>
  <span class="avatar" :class="{ 'avatar-large': large }">
    <img v-if="src" :src="src" alt="头像" />
    <UserRound v-else :size="large ? 32 : 18" :stroke-width="1.7" aria-hidden="true" />
  </span>
</template>
