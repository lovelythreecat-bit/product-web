<script setup lang="ts">
import UiInput from '../../components/ui/UiInput.vue'
import UiButton from '../../components/ui/UiButton.vue'
import AuthShowcase from './AuthShowcase.vue'
import { h, onBeforeUnmount, onMounted, ref } from 'vue'
import AppIcon from '../../components/AppIcon.vue'
import { useRouter } from 'vue-router'
import { session } from './session'
import { ApiError } from '../../api/client'
import { getCaptcha } from '../../api/auth'
import type { Schema } from '../../types/api'
const props = defineProps<{ register?: boolean }>()
const AccountGlyph = () => h(AppIcon, { name: 'account' })
const LockGlyph = () => h('svg', { viewBox:'0 0 24 24', fill:'none', stroke:'currentColor', 'stroke-width':1.6, 'stroke-linecap':'round', 'aria-hidden':'true' }, [h('rect', { x:5, y:10, width:14, height:11, rx:2 }), h('path', { d:'M8 10V7a4 4 0 0 1 8 0v3m-4 5v2' })])
const router = useRouter()
const account = ref(''), password = ref(''), confirmation = ref(''), error = ref('')
const accountError = ref(''), passwordError = ref(''), confirmationError = ref('')
const challenge = ref<Schema<'CaptchaView'>>()
const code = ref(''), captchaError = ref(''), loading = ref(false)
const codeField = ref<InstanceType<typeof UiInput>>()
let requestKey: string | undefined
let expires = 0
const controller = new AbortController()
function edited() { requestKey = undefined; error.value = '' }
async function refreshCode(message = '', focus = false) {
  if (loading.value || session.busy.value || controller.signal.aborted) return
  loading.value = true
  challenge.value = undefined
  code.value = ''
  captchaError.value = message
  const timeout = AbortSignal.timeout(12000)
  try {
    const next = await getCaptcha(AbortSignal.any([controller.signal, timeout]))
    if (!next.image.startsWith('data:image/png;base64,') || !next.challenge_id) throw new Error()
    challenge.value = next
    expires = Date.now() + next.expires_in * 1000
    if (focus) codeField.value?.focus()
  } catch (e) {
    captchaError.value = e instanceof ApiError && e.status === 429
      ? '换图太频繁，请稍后重试。' : '验证码加载失败，请点右侧重试。'
  } finally { loading.value = false }
}
onMounted(() => { void refreshCode() })
onBeforeUnmount(() => { controller.abort(); password.value = ''; confirmation.value = ''; code.value = ''; requestKey = undefined })
async function submit() {
  if (session.busy.value) return
  accountError.value = [...account.value].length < 3 || [...account.value].length > 64 ? '账号需要 3–64 个字符。' : ''
  passwordError.value = [...password.value].length < 10 || [...password.value].length > 128 ? '密码需要 10–128 个字符。' : ''
  confirmationError.value = props.register && password.value !== confirmation.value ? '两次密码不一致，请重新确认。' : ''
  if (accountError.value || passwordError.value || confirmationError.value) return
  error.value = ''
  if (loading.value) return
  if (!challenge.value || Date.now() >= expires) {
    await refreshCode('请按新图片输入验证码。', true)
    return
  }
  if (!/^[a-z0-9]{5}$/i.test(code.value.trim())) {
    captchaError.value = '请输入图片中的 5 位字母或数字。'
    codeField.value?.focus()
    return
  }
  const credentials = { account: account.value, password: password.value,
    captcha_id: challenge.value.challenge_id, captcha_code: code.value.trim() }
  if (props.register) requestKey ??= crypto.randomUUID()
  try {
    if (await session.authenticate(requestKey ? { ...credentials, request_key: requestKey } : credentials)) {
      password.value = ''; confirmation.value = ''; requestKey = undefined
      await router.replace('/workspace')
    }
  } catch (e) {
    if (e instanceof ApiError && e.status === 422 && e.message.includes('验证码')) {
      await refreshCode('验证码错误或已过期，请按新图重新输入。', true)
      return
    }
    // Never surface server validation details, request bodies or credentials.
    if (e instanceof ApiError && e.status === 429) error.value = '尝试次数过多，请稍后再试。'
    else if (e instanceof ApiError && e.status === 0) error.value = props.register ? '网络连接失败，请重试。同一次注册重试会沿用原请求。' : '网络连接失败，请重试登录。'
    else error.value = props.register ? '注册未完成，请检查账号是否已使用，或稍后重试。' : '登录未完成，请检查账号和密码，或稍后重试。'
    await refreshCode()
  }
}
</script>
<template>
  <section class="auth-layout" aria-labelledby="auth-title">
    <AuthShowcase />
    <div class="auth-form-panel">
    <div class="auth-card">
    <h1 id="auth-title">{{ register ? '注册体验' : '欢迎回来' }}</h1>
    <p class="auth-intro">使用账号密码，进入你的创作工作台。</p>
    <nav class="auth-tabs" aria-label="登录或注册"><RouterLink to="/login" :aria-current="!register ? 'page' : undefined" :class="{ active: !register }">登录</RouterLink><RouterLink to="/register" :aria-current="register ? 'page' : undefined" :class="{ active: register }">注册</RouterLink></nav>
    <slot name="notice" />
    <form class="form-stack" :aria-busy="session.busy.value" @submit.prevent="submit" novalidate>
      <div><div class="auth-field-label"><label for="auth-account">账号</label><small id="account-help">3–64 个字符</small></div><UiInput :prefix-icon="AccountGlyph" id="auth-account" v-model="account" :disabled="session.busy.value" autocomplete="username" placeholder="请输入账号" :aria-invalid="!!accountError" aria-describedby="account-help account-error" @input="edited" /><p id="account-error" class="field-error" role="alert">{{ accountError }}</p></div>
      <div><div class="auth-field-label"><label for="auth-password">密码</label><small id="password-help">10–128 个字符</small></div><UiInput :prefix-icon="LockGlyph" id="auth-password" v-model="password" :disabled="session.busy.value" type="password" placeholder="请输入密码" :aria-invalid="!!passwordError" :autocomplete="register ? 'new-password' : 'current-password'" aria-describedby="password-help password-error" @input="edited" /><p id="password-error" class="field-error" role="alert">{{ passwordError }}</p></div>
      <div v-if="register"><label for="auth-confirmation">确认密码</label><UiInput :prefix-icon="LockGlyph" id="auth-confirmation" v-model="confirmation" :disabled="session.busy.value" type="password" autocomplete="new-password" aria-describedby="confirmation-error" :aria-invalid="!!confirmationError" @input="confirmationError = ''; error = ''" /><p id="confirmation-error" class="field-error" role="alert">{{ confirmationError }}</p></div>
      <div>
        <div class="auth-field-label"><label for="auth-captcha">图形验证码</label><small id="captcha-help">不区分大小写</small></div>
        <div class="captcha-row">
          <UiInput id="auth-captcha" ref="codeField" v-model="code" autocomplete="off" autocapitalize="characters"
            :spellcheck="false" maxlength="5" placeholder="输入 5 位验证码" :disabled="session.busy.value"
            aria-describedby="captcha-help captcha-error" :aria-invalid="!!captchaError"
            @input="captchaError = challenge ? '' : captchaError" />
          <button type="button" class="captcha-picture" aria-label="换一张验证码" title="看不清？换一张"
            :disabled="loading || session.busy.value" @click="refreshCode('', true)">
            <img v-if="challenge" :src="challenge.image" alt="图形验证码" draggable="false" />
            <span v-else>{{ loading ? '加载中…' : '重新获取' }}</span>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M20 11a8 8 0 0 0-14-4L4 9m0-5v5h5M4 13a8 8 0 0 0 14 4l2-2m0 5v-5h-5" />
            </svg>
          </button>
        </div>
        <p id="captcha-error" class="field-error" role="alert">{{ captchaError }}</p>
      </div>
      <p v-if="error || session.error.value" class="field-error" role="alert">{{ error || session.error.value }}</p>
      <UiButton type="submit" class="button primary" :disabled="session.busy.value" :loading="session.busy.value">{{ session.busy.value ? '正在提交…' : register ? '创建账号' : '登录' }}</UiButton>
    </form>
    <div class="auth-footer"><p>{{ register ? '已有账号？' : '还没有账号？' }} <RouterLink :to="register ? '/login' : '/register'">{{ register ? '去登录' : '注册体验' }}</RouterLink></p></div>
    </div>
    </div>
  </section>
</template>
<style scoped>
.auth-layout { display:grid; grid-template-columns:minmax(0,1.1fr) minmax(0,.9fr); width:100%; margin:0; padding:16px; min-height:650px; background:var(--color-panel); }
.auth-form-panel { display:flex; align-items:center; justify-content:center; min-width:0; padding:40px 44px; }
.auth-card { width:100%; max-width:380px; margin:0; }
.auth-card h1 { font-size:32px; line-height:1.35; margin:0 0 12px; letter-spacing:-.02em; }
.auth-intro { margin:0; font-size:14px; line-height:1.8; }
.auth-tabs { display:flex; gap:28px; border-bottom:1px solid var(--color-border); margin:26px 0 28px; }
.auth-tabs a { display:flex; align-items:center; justify-content:center; min-width:64px; min-height:48px; padding:10px 8px; text-decoration:none; color:var(--color-muted); border-bottom:2px solid transparent; }
.auth-tabs a:hover { color:var(--color-primary); }
.auth-tabs .active { color:var(--color-primary); border-bottom-color:var(--color-primary); font-weight:600; }
.auth-card .form-stack { gap:16px; }
.captcha-row { display:grid; grid-template-columns:minmax(0,1fr) min(48%,174px); gap:10px; }
.captcha-row :deep(.ui-input-field) { min-width:0; }
.captcha-picture { display:grid; grid-template-columns:minmax(0,1fr) 32px; align-items:center; border:1px solid var(--color-border); border-radius:8px; padding:0; overflow:hidden; height:48px; color:var(--color-primary); background:var(--color-panel); cursor:pointer; font:inherit; font-size:13px; }
.captcha-picture img { display:block; width:100%; height:46px; }
.captcha-picture svg { width:18px; justify-self:center; transition:transform .3s; }
.captcha-picture:hover,.captcha-picture:focus-visible { border-color:var(--color-primary); }
@media(prefers-reduced-motion:no-preference) { .captcha-picture:hover svg { transform:rotate(60deg); } }
@media(max-height:820px),(max-width:800px) {
  .auth-layout .auth-form-panel { padding-block:20px; }
  .auth-card .auth-tabs { margin-block:12px 18px; }
  .auth-card .auth-footer { margin-top:10px; }
  .auth-card .form-stack { gap:12px; }
}
.auth-card :deep(.el-input__wrapper) { background:var(--color-panel); }
.auth-card label { font-size:14px; font-weight:500; }
.auth-field-label { display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; column-gap:12px; margin-bottom:8px; }
.auth-field-label label { margin:0; }
.auth-card small { font-size:12px; line-height:1.5; }
.auth-card :deep(.ui-input) { --el-input-height:48px; font-size:15px; }
.auth-card :deep(.el-input__wrapper) { min-height:48px; }
.auth-card :deep(.el-input__inner) { height:48px; caret-color:var(--color-primary); }
.auth-card .field-error:empty { display:none; }
.auth-card .field-error { margin:6px 0 0; font-size:13px; }
.auth-card .form-stack>.primary { width:100%; min-height:48px; margin-top:6px; font-size:15px; font-weight:600; }
.auth-footer { text-align:center; margin-top:24px; font-size:14px; color:var(--color-muted); }
.auth-footer p { margin:0; }
.auth-footer a { display:inline-flex; align-items:center; min-height:44px; color:var(--color-primary); font-weight:600; text-decoration:none; text-underline-offset:4px; }
.auth-footer a:hover { text-decoration:underline; }
@media(min-height:880px) and (min-width:801px) { .auth-layout { min-height:680px; } }
@media(max-width:1100px) { .auth-form-panel { padding-inline:30px; } }
@media(max-width:800px) { .auth-layout { display:block; max-width:464px; min-height:0; padding:0; margin:0 auto; background:transparent; } .auth-form-panel { padding:54px 32px 40px; } .auth-card { max-width:400px; } .auth-card h1 { font-size:30px; } .auth-tabs { margin-block:30px; } }
@media(max-width:360px) { .auth-form-panel { padding-inline:20px; } }
</style>
