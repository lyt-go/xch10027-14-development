import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }
export type { EntryRow }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

/** 海洋数据总览看板 */
export async function loadDashboard(): Promise<any> {
  const response = await request('/api/analysis/dashboard')
  if (!response.ok) throw new Error('数据看板读取失败')
  return await response.json()
}

/** 站点地图数据 */
export async function loadStationMap(): Promise<any> {
  const response = await request('/api/analysis/station-map')
  if (!response.ok) throw new Error('站点地图读取失败')
  return await response.json()
}

/** 赤潮预警面板 */
export async function loadRedTidePanel(): Promise<any> {
  const response = await request('/api/analysis/red-tide-panel')
  if (!response.ok) throw new Error('赤潮预警数据读取失败')
  return await response.json()
}

/** 跨模块数据链路查询 */
export async function loadCrossChain(endpoint: string, param: string): Promise<any> {
  const response = await request(`/api/analysis/chain/${endpoint}?${param}`)
  if (!response.ok) throw new Error('数据链路查询失败')
  return await response.json()
}

/** 设备与校准状态 */
export async function loadEquipmentStatus(): Promise<any> {
  const response = await request('/api/analysis/equipment-status')
  if (!response.ok) throw new Error('设备状态读取失败')
  return await response.json()
}

/** 栖息地总览 */
export async function loadHabitatOverview(): Promise<any> {
  const response = await request('/api/analysis/habitat-overview')
  if (!response.ok) throw new Error('栖息地数据读取失败')
  return await response.json()
}

/** 批量导入带有效期的船用名别名（重复行幂等去重，不复制归属） */
export async function importStationAliases(
  rows: Record<string, string>[],
  batch = '',
): Promise<ImportResult> {
  const response = await request('/api/station_alias/import', {
    method: 'POST',
    body: JSON.stringify({ rows, batch: batch || null }),
  })
  return await response.json()
}

export type ImportResult = {
  ok: boolean
  total: number
  imported: number
  duplicated: number
  invalid: number
  conflicts: number
  errors: string[]
  items: Record<string, unknown>[]
}

/** 按船用名与原始采样时刻试算历史水样归属回执 */
export async function resolveAliasAttribution(payload: {
  ship_name: string
  sampled_on: string
  manual_station?: string
  manual_evidence?: string
}): Promise<AttributionReceipt> {
  const response = await request('/api/station_alias/resolve', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw new Error('历史水样归属回执获取失败')
  return await response.json()
}

/** 重新打开历史样本详情页时回查归属回执 */
export async function loadSampleReceipt(id: number): Promise<{
  ok: boolean
  entry: EntryRow
  receipt: AttributionReceipt
}> {
  const response = await request(`/api/water_sample_archive/${id}/receipt`)
  if (!response.ok) throw new Error('历史水样归属回执读取失败')
  return await response.json()
}

/** 正式补登记：提交前校验回执，重复提交沿用原申请 */
export async function reregisterSample(
  id: number,
): Promise<{ ok: boolean; message: string; entry: EntryRow; receipt?: AttributionReceipt; resumed?: boolean }> {
  const response = await request(`/api/water_sample_archive/${id}/reregister`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
  return await response.json()
}

export type AttributionReceipt = {
  船用名: string
  采样时刻: string
  生效站号: string
  归属冲突: boolean
  需两站核实: boolean
  可沿用预签泊位证据: boolean
  实际接办站: string
  候选站号: string[]
  待核实站号: string[]
  裁定理由: string
  原签证据: { 预签站号: string; 预签材料: string; 已受理: boolean }
  别名证据行: {
    alias_id: number
    站号: string
    生效起始: string
    生效截止: string
    来源材料: string
    值班站: string
    复核资格: boolean
    回查理由: string
  }[]
  未覆盖别名行: { alias_id: number; 站号: string; 生效起始: string; 生效截止: string; 回查理由: string }[]
}