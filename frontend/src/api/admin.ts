import type { Schema } from '../types/api'
import { id, jsonRequest, query, request, sendIntent, type Intent } from './client'
const root = '/api/v1/admin'
export const getAlipayControl = () => request<Schema<'AlipayControlView'>>(root + '/payments/alipay')
export const startAlipayTrial = () =>
  request<Schema<'RechargeOrderView'>>(root + '/payments/alipay/trial', { method: 'POST' })
export const confirmAlipayTrial = (version: number) =>
  jsonRequest<Schema<'AlipayControlView'>>(root + '/payments/alipay/trial/confirm', 'POST', {
    environment: 'production', enabled: false, expected_version: version,
  })
export const setAlipayControl = (body: Schema<'AlipayControlUpdate'>) =>
  jsonRequest<Schema<'AlipayControlView'>>(root + '/payments/alipay', 'PATCH', body)
export const listUsers = (cursor?: string, status?: string, q?: string) => request<Schema<'CursorPage_AdminUserView_'>>(root + '/users' + query({cursor,status,q}))
export const usersSummary = () => request<Schema<'AdminUsersSummary'>>(root + '/users/summary')
export const listAdminLedger = (cursor?: string, q?: string, page?: number) => request<Schema<'NumberedPage_AdminLedgerEntryView_'>>(root + '/ledger' + query({page,cursor,q}))
export const ledgerSummary = () => request<Schema<'AdminLedgerSummary'>>(root + '/ledger/summary')
export const userAccount = (user: string) => request<Schema<'AccountView'>>(root + '/users/' + id(user) + '/account')
export const setUserStatus = (user: string, body: Schema<'AccountStatusRequest'>) => jsonRequest<Schema<'AccountStatusReceipt'>>(root + '/users/' + id(user) + '/status','PATCH',body)
export const userLedger = (user: string, cursor?: string, page?: number) => request<Schema<'NumberedPage_LedgerEntryView_'>>(root + '/users/' + id(user) + '/ledger' + query({page,cursor}))
export const grantCredits = (intent: Intent<Schema<'CreditGrantRequest'>>) => sendIntent<Schema<'CreditGrantRequest'>, Schema<'CreditGrantView'>>(root + '/credit-grants', intent)
export const registrationConfig = () => request<Schema<'RegistrationConfigView'>>(root + '/registration-credit-config')
export const saveRegistrationConfig = (body: Schema<'RegistrationConfigUpdate'>) => jsonRequest<Schema<'RegistrationConfigView'>>(root + '/registration-credit-config','PATCH',body)
export const listAgents = () => request<Schema<'AgentVersion'>[]>(root + '/agents')
export const getTextDefaultModel = () => request<Schema<'TextDefaultModelView'>>(root + '/text-default-model')
export const saveTextDefaultModel = (body: Schema<'TextDefaultModelUpdate'>) => jsonRequest<Schema<'TextDefaultModelView'>>(root + '/text-default-model','PATCH',body)
export const listTextModels = (cursor?: string) => request<Schema<'TextModelPage'>>(root + '/text-model-configs' + query({cursor}))
export const getTextServiceConnection = () => request<Schema<'TextServiceConnectionView'>>(root + '/text-service-connection')
export const saveTextServiceConnection = (body: Schema<'TextServiceConnectionUpdate'>) => jsonRequest<Schema<'TextServiceConnectionView'>>(root + '/text-service-connection','PATCH',body)
export const getTextModel = (configId: string) => request<Schema<'TextModelView'>>(root + '/text-model-configs/' + id(configId))
export const createTextModel = (body: Schema<'TextModelCreate'>) => jsonRequest<Schema<'TextModelView'>>(root + '/text-model-configs','POST',body)
export const updateTextModel = (configId: string, body: Schema<'TextModelUpdate'>) => jsonRequest<Schema<'TextModelView'>>(root + '/text-model-configs/' + id(configId),'PATCH',body)
export const listTasks = (cursor?: string, state?: string, user_id?: string, q?: string, agent_id?: string, page?: number) => request<Schema<'NumberedPage_TaskDiagnosticView_'>>(root + '/tasks' + query({page,cursor,state,user_id,q,agent_id}))
export const tasksSummary = () => request<Schema<'AdminTasksSummary'>>(root + '/tasks/summary')
export const diagnostics = (task: string) => request<Schema<'TaskDiagnosticView'>>(root + '/tasks/' + id(task) + '/diagnostics')
export const statistics = () => request<Schema<'StatisticsView'>>(root + '/statistics')
export const listInvestigations = (cursor?: string) => request<Schema<'CursorPage_InvestigationView_'>>(root + '/investigations' + query({cursor}))
export const investigation = (task: string) => request<Schema<'InvestigationView'>>(root + '/investigations/' + id(task))
export const openInvestigation = (task: string, body: Schema<'OpenInvestigation'>) => jsonRequest<Schema<'InvestigationView'>>(root + '/tasks/' + id(task) + '/investigations','POST',body)
export const assignInvestigation = (task: string, body: Schema<'AssignInvestigation'>) => jsonRequest<Schema<'InvestigationView'>>(root + '/investigations/' + id(task) + '/assign','POST',body)
export const resolveInvestigation = (task: string, body: Schema<'ResolveInvestigation'>) => jsonRequest<Schema<'ResolutionReceipt'>>(root + '/tasks/' + id(task) + '/resolutions','POST',body)
export const listContentGrants = (cursor?: string) => request<Schema<'CursorPage_ContentGrantView_'>>(root + '/content-access-grants' + query({cursor}))
export const createContentGrant = (body: Schema<'ContentGrantRequest'>) => jsonRequest<Schema<'ContentGrantView'>>(root + '/content-access-grants','POST',body)
export const revokeContentGrant = (grant: string, reason: string) => jsonRequest<Schema<'ContentGrantView'>>(root + '/content-access-grants/' + id(grant) + '/revoke','POST',{reason})
export const readContent = (type: Schema<'ContentScope'>['resource_type'], resource: string, reason: string) => request<Schema<'AuditedContent'>>(root + '/content/' + type + '/' + id(resource) + query({reason}))
export const listAudit = (cursor?: string, action?: string, actor_id?: string, object_id?: string, q?: string, page?: number) => request<Schema<'NumberedPage_AuditView_'>>(root + '/audit' + query({page,cursor,action,actor_id,object_id,q}))
export const auditSummary = () => request<Schema<'AdminAuditSummary'>>(root + '/audit/summary')

export const getParameterConfig = () => request<Schema<'ParameterConfigView'>>(root + '/parameter-config')
export const saveParameterConfig = (body: Schema<'ParameterConfigUpdate'>) => jsonRequest<Schema<'ParameterConfigView'>>(root + '/parameter-config', 'PATCH', body)
