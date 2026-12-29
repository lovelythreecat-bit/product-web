<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { confirmAlipayTrial, getAlipayControl, setAlipayControl, startAlipayTrial } from '../../api/admin'
import { openCheckout, queryOrder } from '../../api/recharge'
import type { Schema } from '../../types/api'
import UiButton from '../../components/ui/UiButton.vue'
import { useAdminRequest } from './shared'

type Control = Schema<'AlipayControlView'>
const state = ref<Control>()
const { busy, run, current } = useAdminRequest()
const warning = ref('')
const notice = ref('')
const trial = computed(() => state.value?.environment === 'production' && !state.value.enabled
  && state.value.blocked === 'unverified' ? state.value.trial_status : undefined)
const reasons = {
  unconfigured: '服务器尚未接入正式收款配置。',
  no_tiers: '未配置充值档位，暂时无法接收新订单。',
  unverified: '正式收款尚未完成上线验收。',
  merchant_changed: '收款商户已变更，请关闭开关，核对商户后重新开启。',
}
const sandbox = computed(() => state.value?.environment === 'sandbox')
const accepting = computed(() => state.value?.enabled && !state.value.blocked)
const label = computed(() => sandbox.value ? '支付宝沙箱' : '支付宝收款')
const hint = computed(() => {
  if (!state.value) return busy.value ? '正在读取收款状态…' : ''
  if (trial.value === 'available') return '仅管理员可实付 1 元，到账 10 积分。请使用与收款方不同的支付宝账号。'
  if (trial.value === 'pending') return '等待验收订单付款。已扫码付款请查询结果，切勿重复支付。'
  if (trial.value === 'paid') return '已支付 1 元，10 积分已到账。请核对支付宝商家账单后确认验收。'
  if (state.value.blocked) return reasons[state.value.blocked]
  if (sandbox.value) return '沙箱环境不会收取真实款项。'
  return accepting.value ? '关闭后停止新订单，已有订单仍可查单和到账。' : '开启后，用户可通过支付宝付款充值积分。'
})
async function load() {
  const ok = await run(getAlipayControl, value => { state.value = value })
  if (!ok && current()) warning.value = '无法读取收款状态，请重试。'
}
async function toggle() {
  notice.value = ''
  const previous = state.value
  if (!previous || busy.value || (previous.blocked && !previous.enabled)) return
  warning.value = ''
  const ok = await run(() => setAlipayControl({
    enabled: !previous.enabled, expected_version: previous.version, environment: previous.environment,
  }), value => { state.value = value })
  if (!ok && current()) {
    state.value = undefined
    warning.value = '未能确认本次操作，已重新读取状态。'
    await load()
  }
}
async function payTrial() {
  if (busy.value || !['available', 'pending'].includes(trial.value ?? '')) return
  warning.value = notice.value = ''
  const ok = await run(startAlipayTrial, order => {
    if (order.amount_fen !== 100 || order.credits !== 10 || !/^[0-9a-f]{32}$/.test(order.order_no))
      throw new Error()
    if (order.status === 'paid') {
      if (state.value) state.value.trial_status = 'paid'
      return
    }
    if (order.status !== 'pending' || !order.checkout_url) throw new Error()
    if (state.value) {
      state.value.trial_status = 'pending'
      state.value.trial_order_no = order.order_no
    }
    openCheckout(order.checkout_url, false)
  })
  if (!ok && current()) {
    warning.value = '未能打开支付宝，请先核对订单状态。'
    await load()
  }
}
async function checkTrial() {
  const number = state.value?.trial_order_no
  if (busy.value || !number || trial.value !== 'pending') return
  warning.value = notice.value = ''
  const ok = await run(() => queryOrder(number), order => {
    if (order.status === 'pending') notice.value = '暂未收到到账确认，请稍后再查。'
    if (order.status === 'closed') notice.value = '原订单已关闭，可重新验收。'
  })
  if (!ok && current()) warning.value = '暂时无法查询，请稍后重试，切勿重复付款。'
  if (current()) await load()
}
async function confirmTrial() {
  const previous = state.value
  if (!previous || busy.value || trial.value !== 'paid') return
  warning.value = notice.value = ''
  const ok = await run(() => confirmAlipayTrial(previous.version), value => {
    state.value = value
    notice.value = '已通过验收。公开收款仍关闭，可使用右侧开关开启。'
  })
  if (!ok && current()) {
    warning.value = '验收未确认，请核对收款和积分流水后重试。'
    await load()
  }
}
function resume(event: PageTransitionEvent) {
  if (event.persisted && !busy.value) void load()
}
onMounted(() => { window.addEventListener('pageshow', resume); void load() })
onBeforeUnmount(() => window.removeEventListener('pageshow', resume))
</script>
<template>
  <section class="collection-control" :aria-label="label">
    <div aria-live="polite">
      <div class="collection-heading">
        <strong>{{ label }}</strong>
        <span v-if="state" :class="{ accepting }">
          {{ accepting ? '已开启' : state.enabled ? '已暂停' : '已关闭' }}
        </span>
      </div>
      <p v-if="hint" id="alipay-hint">{{ hint }}</p>
      <div v-if="trial" class="trial-actions">
        <UiButton v-if="trial === 'available'" type="button" class="button primary" :disabled="busy" @click="payTrial">1 元验收</UiButton>
        <template v-else-if="trial === 'pending'">
          <UiButton type="button" class="button primary" :disabled="busy" @click="checkTrial">查询付款结果</UiButton>
          <UiButton type="button" class="button" :disabled="busy" @click="payTrial">继续支付 1 元</UiButton>
        </template>
        <UiButton v-else-if="trial === 'paid'" type="button" class="button primary" :disabled="busy" @click="confirmTrial">已核对收款，确认验收</UiButton>
      </div>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="warning" role="alert" class="field-error">{{ warning }}</p>
    </div>
    <button v-if="state" class="collection-switch" type="button" role="switch"
      :aria-label="label" aria-describedby="alipay-hint" :aria-checked="state.enabled"
      :disabled="busy || (!!state.blocked && !state.enabled)" @click="toggle">
      <span />
    </button>
    <UiButton v-else-if="!busy" class="button" type="button" @click="warning=''; load()">重试</UiButton>
  </section>
</template>
<style scoped>
.collection-control { display:flex; align-items:center; justify-content:space-between; gap:16px; border-bottom:1px solid var(--color-border); padding:0 0 14px; }
.collection-heading { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.collection-heading strong { font-size:16px; }
.trial-actions { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
.trial-actions .button { margin:0; }
.collection-heading span { color:var(--color-muted); font-size:13px; }
.collection-heading .accepting { color:var(--color-primary); font-weight:600; }
.collection-control p { font-size:13px; line-height:1.5; margin:4px 0 0; }
.collection-control p:not(.field-error) { color:var(--color-muted); }
.collection-switch { display:grid; place-items:center; flex:none; width:48px; height:44px; background:transparent; border:none; cursor:pointer; padding:0; }
.collection-switch span { display:block; width:44px; height:24px; border-radius:14px; background:var(--color-muted); padding:3px; box-sizing:border-box; }
.collection-switch span::before { display:block; content:''; background:white; width:18px; height:18px; border-radius:50%; }
.collection-switch[aria-checked=true] span { background:var(--color-primary); }
.collection-switch[aria-checked=true] span::before { transform:translateX(20px); }
.collection-switch:disabled { opacity:.5; cursor:not-allowed; }
.collection-switch:focus-visible { outline:2px solid var(--color-primary); outline-offset:2px; }
</style>
