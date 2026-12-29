import type { Schema } from '../types/api'
import { request } from './client'

const base = '/api/v1/payments/alipay'
export type Tier = Schema<'RechargeTier'>
export type Order = Schema<'RechargeOrderView'>
export type Options = Schema<'RechargeOptions'>
export const options = () => request<Options>(base + '/options')
export const createOrder = (input: Schema<'RechargeRequest'>) =>
  request<Order>(base + '/orders', { method: 'POST', body: JSON.stringify(input) })
export const queryOrder = (number: string) =>
  request<Order>(base + '/orders/' + encodeURIComponent(number) + '/query', { method: 'POST' })

export function openCheckout(url: string, sandbox: boolean) {
  const gateway = sandbox ? 'https://openapi-sandbox.dl.alipaydev.com' : 'https://openapi.alipay.com'
  const target = new URL(url)
  if (target.origin !== gateway || target.pathname !== '/gateway.do' || target.username || target.password)
    throw new Error('支付宝收银台地址无效')
  window.location.assign(target.href)
}
