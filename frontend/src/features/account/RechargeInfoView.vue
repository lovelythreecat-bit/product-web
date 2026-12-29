<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError } from '../../api/client'
import { createOrder, openCheckout, options, queryOrder, type Options, type Order, type Tier } from '../../api/recharge'
import UiButton from '../../components/ui/UiButton.vue'
import AppIcon from '../../components/AppIcon.vue'
import { session } from '../auth/session'

const route = useRoute(), router = useRouter()
const catalog = ref<Options>(), choice = ref<Tier | 'custom'>()
const customYuan = ref('')
const selected = computed<Tier | undefined>(() => {
  if (choice.value !== 'custom') return choice.value
  const rule = catalog.value?.custom
  if (!rule || !/^[0-9]+$/.test(customYuan.value)) return
  const yuan = Number(customYuan.value)
  if (yuan < rule.min_yuan || yuan > rule.max_yuan) return
  return { amount_fen: yuan * 100, credits: yuan * rule.credits_per_yuan }
})
const order = ref<Order>(), number = ref('')
const balanceError = ref(false), busy = ref(false), error = ref('')
const storageKey = 'recharge:' + session.profile.value?.user_id
const waiting = computed(() => number.value && (!order.value || order.value.status === 'pending'))
let intent: (Tier & { request_key: string }) | undefined
let active = true, timer: ReturnType<typeof setTimeout> | undefined

function price(fen: number) { return '¥' + (fen / 100).toFixed(2) }
function remember(value: string) {
  try {
    if (value) sessionStorage.setItem(storageKey, value)
    else sessionStorage.removeItem(storageKey)
  } catch { /* The return URL still carries the order reference. */ }
}
async function refresh() {
  balanceError.value = false
  try { await session.refreshAccount() } catch { balanceError.value = true }
}
async function load() {
  error.value = ''
  busy.value = true
  try {
    catalog.value = await options()
    choice.value = undefined
    customYuan.value = ''
    intent = undefined
  } catch { error.value = '暂时无法读取充值档位，请重试。' }
  finally { busy.value = false }
}
async function pay() {
  const tier = selected.value
  if (!tier || !catalog.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (intent?.amount_fen !== tier.amount_fen)
      intent = { amount_fen: tier.amount_fen, credits: tier.credits, request_key: crypto.randomUUID() }
    const result = await createOrder(intent)
    if (!active) return
    if (result.status === 'pending' && result.checkout_url) {
      remember(result.order_no)
      openCheckout(result.checkout_url, catalog.value.sandbox)
    } else {
      number.value = result.order_no
      order.value = result
      if (result.status === 'paid') await refresh()
    }
  } catch (e) {
    if (e instanceof ApiError && [403, 409].includes(e.status)) {
      catalog.value = undefined
      error.value = '充值档位已更新，请重新读取并确认。'
    } else error.value = '暂时无法打开支付宝，请稍后重试。'
  } finally { busy.value = false }
}
async function check(retries = 0) {
  if (busy.value || !number.value) return
  clearTimeout(timer)
  busy.value = true
  error.value = ''
  try {
    const result = await queryOrder(number.value)
    if (!active) return
    order.value = result
    if (result.status !== 'pending') {
      remember('')
      if (result.status === 'paid') await refresh()
    } else if (retries > 0) timer = setTimeout(() => check(retries - 1), 4000)
  } catch { error.value = '暂时无法确认订单状态。如果已付款，请勿重复支付，稍后重新查询。' }
  finally { busy.value = false }
}
async function reset() {
  clearTimeout(timer)
  remember('')
  order.value = undefined
  number.value = ''
  await router.replace('/recharge')
  await load()
}

async function restoreOrder() {
  let reference = route.query.order
  try { reference ||= sessionStorage.getItem(storageKey) } catch { /* storage unavailable */ }
  if (typeof reference === 'string' && /^[0-9a-f]{32}$/.test(reference)) number.value = reference
  await refresh()
  if (active) await (number.value ? check(3) : load())
}
function resume(event: PageTransitionEvent) {
  if (event.persisted) void restoreOrder()
}
onMounted(() => {
  window.addEventListener('pageshow', resume)
  void restoreOrder()
})
onBeforeUnmount(() => {
  active = false
  clearTimeout(timer)
  window.removeEventListener('pageshow', resume)
})
</script>

<template>
  <section class="panel recharge-panel" aria-label="充值积分">
    <h1>充值积分</h1>
    <div class="balance">
      <span>当前可用积分</span>
      <strong>{{ session.account.value?.available ?? '—' }}</strong>
      <span v-if="session.account.value">冻结 {{ session.account.value.frozen }}</span>
    </div>
    <p v-if="balanceError" role="alert" class="field-error">当前余额未刷新。<button type="button" @click="refresh">重新读取</button></p>

    <template v-if="number">
      <div aria-live="polite" class="notice">
        <strong v-if="order?.status === 'paid'">{{ order.credits }} 积分已到账</strong>
        <strong v-else-if="order?.status === 'closed'">交易已关闭</strong>
        <strong v-else>{{ busy ? '正在查询支付结果…' : '等待支付确认' }}</strong>
        <p v-if="order">订单金额 {{ price(order.amount_fen) }} · {{ order.credits }} 积分</p>
        <p>订单号 {{ number }}</p>
        <p v-if="waiting && !error">如已付款，请勿重复支付。到账后可在个人中心查看积分流水。</p>
      </div>
      <p v-if="error" role="alert" class="field-error">{{ error }}</p>
      <div class="actions">
        <RouterLink v-if="session.profile.value?.role === 'admin'" class="button" to="/admin/credits">返回积分管理</RouterLink>
        <UiButton v-if="waiting" type="button" class="button primary" :disabled="busy" @click="check()">查询支付结果</UiButton>
        <RouterLink v-if="order?.status === 'paid'" class="button primary" to="/account">查看积分流水</RouterLink>
        <UiButton type="button" class="button" :disabled="busy" @click="reset">返回充值页</UiButton>
      </div>
    </template>
    <template v-else-if="catalog?.tiers.length">
      <fieldset :disabled="busy">
        <legend>选择充值金额</legend>
        <div class="tiers">
          <label v-for="tier in catalog.tiers" :key="tier.amount_fen" :class="{ selected: choice === tier }">
            <input v-model="choice" type="radio" name="tier" :value="tier" />
            <strong>{{ price(tier.amount_fen) }}</strong>
            <span>{{ tier.credits }} 积分</span>
          </label>
          <label v-if="catalog.custom" :class="{ selected: choice === 'custom' }">
            <input v-model="choice" type="radio" name="tier" value="custom" />
            <strong>自定义</strong>
            <span>{{ catalog.custom.min_yuan }}～{{ catalog.custom.max_yuan }} 元</span>
          </label>
        </div>
        <div v-if="catalog.custom && choice === 'custom'" class="custom-amount">
          <label for="custom-yuan">充值金额（元）</label>
          <input id="custom-yuan" v-model="customYuan" inputmode="numeric" autocomplete="off"
            placeholder="请输入整数金额" aria-describedby="custom-quote"
            :aria-invalid="!!customYuan && !selected" />
          <span id="custom-quote" aria-live="polite" :class="{ 'field-error': customYuan && !selected }">
            <template v-if="selected">预计到账 {{ selected.credits }} 积分</template>
            <template v-else>请输入 {{ catalog.custom.min_yuan }}～{{ catalog.custom.max_yuan }} 元的整数金额</template>
          </span>
        </div>
      </fieldset>
      <p v-if="catalog.custom" class="hint">每 1 元可兑换 {{ catalog.custom.credits_per_yuan }} 积分</p>
      <p v-if="catalog.sandbox" class="notice">当前为支付宝沙箱环境，请使用沙箱账号和沙箱资金，不会发生真实扣款。</p>
      <p class="hint">将跳转至支付宝电脑网站收银台，付款确认后积分自动到账。</p>
      <p v-if="error" role="alert" class="field-error">{{ error }}</p>
      <UiButton type="button" class="button primary" :disabled="busy || !selected" @click="pay">
        {{ busy ? '正在打开收银台…' : '支付宝支付' }} {{ selected && !busy ? price(selected.amount_fen) : '' }}
      </UiButton>
    </template>
    <template v-else-if="catalog">
      <div class="notice"><strong><AppIcon name="info" /> 在线充值暂未开放</strong>
        <p>目前可使用注册赠送和管理员发放的积分。</p>
      </div>
    </template>
    <template v-else-if="error">
      <p role="alert" class="field-error">{{ error }}</p>
      <UiButton class="button" type="button" @click="load">重新读取</UiButton>
    </template>
    <p v-else role="status">正在读取充值信息…</p>
    <RouterLink class="back" to="/workspace">返回创作工作台</RouterLink>
  </section>
</template>

<style scoped>
.recharge-panel { max-width:760px; margin:32px auto; padding:32px; }
h1 { font-size:24px; margin:0 0 24px; }
.balance,.actions { display:flex; align-items:center; flex-wrap:wrap; gap:12px; }
.balance,.hint,.notice p,.tiers span { color:var(--color-muted); font-size:14px; }
.balance { padding-bottom:20px; border-bottom:1px solid var(--color-border); }
.balance strong { font-size:32px; font-variant-numeric:tabular-nums; color:var(--color-primary); overflow-wrap:anywhere; }
fieldset { border:0; margin:24px 0; padding:0; min-width:0; }
legend { font-weight:600; padding:0; margin:0 0 14px; }
.tiers { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(122px,100%),1fr)); gap:10px; }
.tiers label { display:grid; gap:6px; grid-template-columns:1fr auto; cursor:pointer; padding:14px 10px; border:1px solid var(--color-border); border-radius:12px; }
.tiers input { grid-column:2; grid-row:1; accent-color:var(--color-primary); }
.tiers strong { font-size:18px; }
.tiers span { grid-column:1/-1; }
.custom-amount { display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin-top:16px; font-size:14px; }
.custom-amount input { width:150px; padding:10px; border-radius:8px; border:1px solid var(--color-border); background:transparent; color:inherit; }
.tiers label:hover,.tiers .selected { border-color:var(--color-primary); }
.tiers .selected { color:var(--color-primary); background:var(--color-message); box-shadow:inset 0 0 0 1px var(--color-primary); }
.notice { padding:18px; margin:22px 0; border-radius:12px; background:var(--color-message); overflow-wrap:anywhere; }
.notice strong { display:flex; align-items:center; gap:8px; font-size:18px; }
.notice svg { width:22px; height:22px; color:var(--color-primary); }
.notice p { margin:8px 0 0; }
.hint { margin:16px 0; }
.recharge-panel>.button.primary { width:100%; min-height:46px; }
.back { display:block; width:fit-content; margin:24px auto 0; color:var(--color-primary); }
@media(max-width:700px) { .recharge-panel { padding:20px 16px; margin:8px auto; } }
</style>
