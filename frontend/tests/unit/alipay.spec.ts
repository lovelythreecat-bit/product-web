import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import RechargeInfoView from '../../src/features/account/RechargeInfoView.vue'
import { session } from '../../src/features/auth/session'
import * as api from '../../src/api/recharge'

vi.mock('../../src/features/auth/session', () => ({
  session: { profile: ref({ user_id: 'user' }), account: ref({ available: 17, frozen: 2 }), refreshAccount: vi.fn() },
}))
vi.mock('../../src/api/recharge', () => ({
  options: vi.fn(), createOrder: vi.fn(), queryOrder: vi.fn(), openCheckout: vi.fn(),
}))
const tier = { amount_fen: 101, credits: 23 }
const number = 'a'.repeat(32)
const pending = { ...tier, order_no: number, status: 'pending' as const }
let wrapper: VueWrapper
async function show(path = '/recharge') {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/:pathMatch(.*)*', component: RechargeInfoView },
  ] })
  await router.push(path)
  wrapper = mount(RechargeInfoView, { global: { plugins: [router] } })
  await flushPromises()
}
afterEach(() => {
  wrapper?.unmount()
  sessionStorage.removeItem('recharge:user')
  vi.resetAllMocks()
})

it('keeps the unconfigured page read-only', async () => {
  vi.mocked(api.options).mockResolvedValue({ sandbox: false, tiers: [] })
  await show('/recharge?trade_status=TRADE_SUCCESS')
  expect(wrapper.text()).toContain('在线充值暂未开放')
  expect(wrapper.find('input').exists()).toBe(false)
  expect(api.createOrder).not.toHaveBeenCalled()
  expect(api.queryOrder).not.toHaveBeenCalled()
})

it('submits only the selected quote and reuses its request key after a network error', async () => {
  vi.mocked(api.options).mockResolvedValue({ sandbox: true, tiers: [tier] })
  const url = 'https://openapi-sandbox.dl.alipaydev.com/gateway.do?sign=test'
  vi.mocked(api.createOrder).mockRejectedValueOnce(new Error()).mockResolvedValue({ ...pending, checkout_url: url })
  await show()
  expect(wrapper.text()).toContain('支付宝沙箱环境')
  expect(wrapper.text()).toContain('不会发生真实扣款')
  const pay = wrapper.get('button.primary')
  expect(pay.attributes('disabled')).toBeDefined()
  await wrapper.get('input').setValue(true)
  expect(pay.text()).toContain('¥1.01')
  await pay.trigger('click')
  await flushPromises()
  await pay.trigger('click')
  await flushPromises()
  const calls = vi.mocked(api.createOrder).mock.calls
  expect(calls[0][0]).toEqual({ ...tier, request_key: expect.any(String) })
  expect(calls[1]).toEqual(calls[0])
  expect(api.openCheckout).toHaveBeenCalledWith(url, true)
  expect(sessionStorage.getItem('recharge:user')).toBe(number)
})

it('quotes custom whole yuan, rejects invalid amounts and switches back to presets', async () => {
  const tiers = [10, 20, 50, 100].map(yuan => ({ amount_fen: yuan * 100, credits: yuan * 10 }))
  vi.mocked(api.options).mockResolvedValue({
    sandbox: true, tiers, custom: { min_yuan: 1, max_yuan: 1000, credits_per_yuan: 10 },
  })
  vi.mocked(api.createOrder).mockRejectedValue(new Error())
  await show()
  const choices = wrapper.findAll('input[type=radio]')
  expect(choices).toHaveLength(5)
  await choices[4].setValue(true)
  const input = wrapper.get('#custom-yuan')
  const pay = wrapper.get('button.primary')
  for (const value of ['', '0', '-1', '1.5', '1e2', '1001', 'abc']) {
    await input.setValue(value)
    expect(pay.attributes('disabled')).toBeDefined()
  }
  for (const yuan of [1, 1000, 37]) {
    await input.setValue(String(yuan))
    expect(wrapper.get('#custom-quote').text()).toContain(String(yuan * 10) + ' 积分')
    expect(pay.attributes('disabled')).toBeUndefined()
  }
  await pay.trigger('click')
  await flushPromises()
  expect(api.createOrder).toHaveBeenCalledWith({ amount_fen: 3700, credits: 370, request_key: expect.any(String) })
  await choices[1].setValue(true)
  expect(wrapper.find('#custom-yuan').exists()).toBe(false)
  expect(pay.text()).toContain('¥20.00')
})

it('requires a server confirmation on return, then refreshes the balance', async () => {
  vi.mocked(api.queryOrder).mockResolvedValueOnce(pending).mockResolvedValueOnce({ ...pending, status: 'paid' })
  await show('/recharge?order=' + number + '&trade_status=TRADE_SUCCESS')
  expect(wrapper.text()).toContain('等待支付确认')
  expect(wrapper.text()).not.toContain('积分已到账')
  expect(api.queryOrder).toHaveBeenCalledWith(number)
  await wrapper.get('button.primary').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('23 积分已到账')
  expect(session.refreshAccount).toHaveBeenCalledTimes(2)
  expect(api.createOrder).not.toHaveBeenCalled()
})
