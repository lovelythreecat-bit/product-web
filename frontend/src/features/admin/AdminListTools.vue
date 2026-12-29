<script setup lang="ts">
import { ref } from 'vue'
import UiButton from '../../components/ui/UiButton.vue'

defineProps<{ label: string }>()
const expanded = ref(false)
</script>

<template>
  <div class="admin-list-tools" :class="{ expanded }">
    <UiButton class="button tools-toggle" type="button" :aria-expanded="expanded" @click="expanded = !expanded">
      {{ expanded ? '返回列表' : label }}
    </UiButton>
    <div class="tools-content" @submit="expanded = false"><slot /></div>
  </div>
</template>
