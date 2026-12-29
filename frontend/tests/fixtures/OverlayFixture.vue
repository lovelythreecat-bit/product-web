<script setup lang="ts">
import { ref } from 'vue'
import AppDialog from '../../src/components/AppDialog.vue'
import AppDrawer from '../../src/components/AppDrawer.vue'
const formOpen=ref(false), formSubmits=ref(0)
const formPurpose=ref<'read'|'edit'|'charge'|'delete'>('edit')
const formVariant=ref<'dialog'|'drawer'>('dialog')
const charge=ref(false),detail=ref(false),edit=ref(false),preview=ref(false),remove=ref(false)
</script>
<template><main><h1>作品管理</h1><button class="button" @click="charge=true">打开收费确认</button><button class="button" @click="detail=true">打开详情</button><button class="button" @click="edit=true">编辑资料</button><button class="button" @click="preview=true">预览</button><button class="button" @click="remove=true">删除确认</button><AppDialog v-model:open="remove" title="删除作品" purpose="delete"><p>确定删除这件作品吗？</p><template #actions><button class="button danger" @click="remove=false">删除</button></template></AppDialog><AppDialog v-model:open="charge" title="确认本次费用" purpose="charge"><p>本次无需支付费用。</p><template #actions><button class="button primary" @click="charge=false">确认</button></template></AppDialog><AppDrawer v-model:open="detail" title="任务详情"><p v-for="n in 40" :key="n">商品主图 {{ n }} · 已完成</p></AppDrawer><AppDrawer v-model:open="edit" title="编辑商品资料" purpose="edit"><label for="product">商品名称</label><input id="product" data-initial-focus value="陶瓷马克杯"/><template #actions><button class="button primary" @click="edit=false">保存</button></template></AppDrawer><AppDialog v-model:open="preview" title="作品预览"><p>简洁杯身，适合办公与居家场景。</p></AppDialog><form id="parent-overlay-form" @submit.prevent="formSubmits++">
<label>打开方式<select v-model="formVariant"><option value="dialog">对话框</option><option value="drawer">侧栏</option></select></label>
<label>操作类型<select v-model="formPurpose"><option value="read">查看</option><option value="edit">编辑</option><option value="charge">费用确认</option><option value="delete">删除</option></select></label>
<button type="button" class="button" @click="formOpen=true">查看提交内容</button>
<output data-testid="form-submits" hidden>{{ formSubmits }}</output><output data-testid="form-open" hidden>{{ formOpen }}</output>
<component :is="formVariant === 'dialog' ? AppDialog : AppDrawer" v-model:open="formOpen" title="核对提交内容" :purpose="formPurpose">
<p>请核对资料后再提交。</p>
<template #actions><button type="submit" form="parent-overlay-form" class="button primary">确认提交</button></template>
</component></form></main></template>
