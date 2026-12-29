import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { ref } from 'vue'
import AlipayControl from '../../src/features/admin/AlipayControl.vue'
import { confirmAlipayTrial, getAlipayControl, setAlipayControl, startAlipayTrial } from '../../src/api/admin'
import { openCheckout, queryOrder } from '../../src/api/recharge'

vi.mock('../../src/features/auth/session', () => ({ session: { epoch: ref(1) } }))
vi.mock('../../src/api/admin', () => ({ getAlipayControl: vi.fn(), setAlipayControl: vi.fn(), startAlipayTrial: vi.fn(), confirmAlipayTrial: vi.fn() }))
vi.mock('../../src/api/recharge', () => ({ openCheckout: vi.fn(), queryOrder: vi.fn() }))

const off = { environment: 'production' as const, enabled: false, version: 0, blocked: null }
const on = { ...off, enabled: true, version: 1 }
let wrapper: VueWrapper
async function show() {
  wrapper = mount(AlipayControl)
  await flushPromises()
  return wrapper.get('[role=switch]')
}
afterEach(() => { wrapper?.unmount(); vi.resetAllMocks() })

it('lets an admin pay exactly one yuan, check and confirm before separately enabling public checkout', async () => {
  const number = 'a'.repeat(32)
  const initial = { ...off, blocked: 'unverified' as const, version: 1 }
  vi.mocked(getAlipayControl).mockResolvedValueOnce({ ...initial, trial_status: 'available' })
    .mockResolvedValueOnce({ ...initial, trial_status: 'paid', trial_order_no: number })
  const order = { order_no: number, amount_fen: 100, credits: 10 }
  const url = 'https://openapi.alipay.com/gateway.do'
  vi.mocked(startAlipayTrial).mockResolvedValue({ ...order, status: 'pending', checkout_url: url })
  vi.mocked(queryOrder).mockResolvedValue({ ...order, status: 'paid' })
  vi.mocked(confirmAlipayTrial).mockResolvedValue({ ...off, version: 2 })
  const toggle = await show()
  expect(toggle.attributes('disabled')).toBeDefined()
  expect(wrapper.text()).toContain('1 元验收')
  for (const label of ['1 元验收', '查询付款结果', '已核对收款，确认验收']) {
    await wrapper.findAll('button').find(b=>b.text()===label)!.trigger('click')
    await flushPromises()
  }
  expect(openCheckout).toHaveBeenCalledWith(url, false)
  expect(queryOrder).toHaveBeenCalledWith(number)
  expect(confirmAlipayTrial).toHaveBeenCalledWith(1)
  expect(toggle.attributes('disabled')).toBeUndefined()
  expect(toggle.attributes('aria-checked')).toBe('false')
  expect(setAlipayControl).not.toHaveBeenCalled()
})

it('prevents enabling unconfigured payments', async () => {
  vi.mocked(getAlipayControl).mockResolvedValue({ ...off, blocked: 'unconfigured' })
  const button = await show()
  expect(wrapper.text()).toContain('尚未接入正式收款配置')
  expect(button.attributes('disabled')).toBeDefined()
  expect(setAlipayControl).not.toHaveBeenCalled()
})

it('sends explicit versioned updates and only reflects acknowledged changes', async () => {
  vi.mocked(getAlipayControl).mockResolvedValue(off)
  vi.mocked(setAlipayControl).mockResolvedValueOnce(on).mockResolvedValueOnce({ ...off, version: 2 })
  const button = await show()
  expect(button.attributes('aria-checked')).toBe('false')
  await button.trigger('click')
  await flushPromises()
  expect(setAlipayControl).toHaveBeenCalledWith({ environment: 'production', enabled: true, expected_version: 0 })
  expect(button.attributes('aria-checked')).toBe('true')
  expect(wrapper.text()).toContain('已有订单仍可查单和到账')
  await button.trigger('click')
  await flushPromises()
  expect(setAlipayControl).toHaveBeenLastCalledWith({ environment: 'production', enabled: false, expected_version: 1 })
  expect(button.attributes('aria-checked')).toBe('false')
})

it('rechecks server state after a conflict and labels sandbox explicitly', async () => {
  vi.mocked(getAlipayControl).mockResolvedValueOnce({ ...off, environment: 'sandbox' })
    .mockResolvedValueOnce({ ...on, environment: 'sandbox' })
  vi.mocked(setAlipayControl).mockRejectedValueOnce(new Error())
  const button = await show()
  expect(button.attributes('aria-label')).toBe('支付宝沙箱')
  await button.trigger('click')
  await flushPromises()
  expect(wrapper.get('[role=switch]').attributes('aria-checked')).toBe('true')
  expect(getAlipayControl).toHaveBeenCalledTimes(2)
  expect(wrapper.text()).toContain('已重新读取状态')
})
