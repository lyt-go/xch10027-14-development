import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  importStationAliases,
  listEntries,
  loadRedTidePanel,
  loadSampleReceipt,
  loadStationMap,
  moduleMeta,
  reregisterSample,
  runAction as applyAction,
  type AttributionReceipt,
  type EntryRow,
  type ImportResult,
} from '@/api/backend-service'

const ALIAS_COLUMNS = ['船用名', '站号', '生效起始', '生效截止', '来源材料', '值班站', '备注说明']

export function useWorkbench(moduleKey: string) {
  const meta = moduleMeta(moduleKey)
  const rows = ref<EntryRow[]>([])
  const total = ref(0)
  const errorMessage = ref('')
  const filters = ref<Record<string, string>>({})
  const filterFields = meta.fields.slice(0, 3)
  const showCreate = ref(false)
  const creating = ref(false)
  const createValues = ref<Record<string, string>>({})

  // 跨模块面板数据
  const stationMapData = ref<any>(null)
  const redTideData = ref<any>(null)
  const redTideRisk = ref<string>('low')

  // 站点别名：批量导入面板
  const showImport = ref(false)
  const importing = ref(false)
  const importText = ref('')
  const importBatch = ref('')
  const importResult = ref<ImportResult | null>(null)

  // 历史水样：归属回执详情（重新打开后继续办理原申请）
  const showReceipt = ref(false)
  const receiptLoading = ref(false)
  const selectedSample = ref<EntryRow | null>(null)
  const receipt = ref<AttributionReceipt | null>(null)

  const isAliasModule = meta.key === 'station_alias'
  const isArchiveModule = meta.key === 'water_sample_archive'

  const stats = computed(() => [
    { label: meta.metrics[0], value: total.value },
    { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
    {
      label: meta.metrics[2],
      value: rows.value.filter((row) => String(row.status) === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
    },
  ])

  const stationChains = computed(() => {
    if (meta.key !== 'station_register' || !rows.value.length) return []
    const qualityCount = rows.value.reduce((sum, r) => sum + (Number(r._link_quality) || 0), 0)
    const nutrientCount = rows.value.reduce((sum, r) => sum + (Number(r._link_nutrient) || 0), 0)
    const redtideCount = rows.value.reduce((sum, r) => sum + (Number(r._link_redtide) || 0), 0)
    return [
      { label: '水质监测', value: qualityCount + '条', detail: '站点→水质→营养盐→赤潮' },
      { label: '营养盐监测', value: nutrientCount + '条', detail: '营养盐富集化分析' },
      { label: '赤潮预警', value: redtideCount + '条', detail: '赤潮风险等级关联' },
      { label: '站点总数', value: rows.value.length + '个', detail: '运行中/已建站/待建站' },
    ]
  })

  const statusSummary = computed(() =>
    meta.statuses.map((status) => ({
      status,
      count: rows.value.filter((row) => String(row.status) === status).length,
    })),
  )

  function extractCrossLinks(row: EntryRow): string[] {
    const links: string[] = []
    const prefix = '_link_'
    for (const key of Object.keys(row)) {
      if (key.startsWith(prefix) && row[key] !== undefined) {
        const label = key.replace(prefix, '')
        links.push(`${label}: ${row[key]}`)
      }
    }
    return links.length ? links : ['—']
  }

  function resetFilters() {
    filters.value = {}
    void reload()
  }

  async function exportRows() {
    errorMessage.value = ''
    try {
      await downloadEntries(meta.key, filters.value)
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '导出失败'
    }
  }

  function openCreate() {
    createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
    errorMessage.value = ''
    showCreate.value = true
  }

  async function submitCreate() {
    creating.value = true
    errorMessage.value = ''
    try {
      const result = await createEntry(meta.key, createValues.value)
      if (!result.ok) throw new Error(result.message)
      showCreate.value = false
      await reload()
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '登记失败'
    } finally {
      creating.value = false
    }
  }

  async function runAction(action: string, row: EntryRow) {
    errorMessage.value = ''
    try {
      // 正式补登记走专用接口：提交前强制校验历史水样归属回执。
      if (isArchiveModule && action === '正式补登记') {
        const result = await reregisterSample(Number(row.id))
        if (!result.ok) throw new Error(result.message)
      } else {
        const result = await applyAction(meta.key, Number(row.id), action)
        if (!result.ok) throw new Error(result.message)
      }
      await reload()
      if (isArchiveModule && showReceipt.value && selectedSample.value?.id === row.id) {
        await openReceipt(row.id)
      }
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '操作失败'
    }
  }

  // ── 站点别名导入 ────────────────────────────────────────

  function openImport() {
    importText.value = ALIAS_COLUMNS.join(',') + '\n'
    importBatch.value = ''
    importResult.value = null
    errorMessage.value = ''
    showImport.value = true
  }

  function parseAliasText(text: string): Record<string, string>[] {
    const lines = text
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)
    if (!lines.length) return []
    let columns = ALIAS_COLUMNS
    const body: string[] = []
    const firstCells = lines[0].split(',').map((cell) => cell.trim())
    if (firstCells.every((cell) => ALIAS_COLUMNS.includes(cell))) {
      columns = firstCells
    } else {
      body.push(lines[0])
    }
    body.push(...lines.slice(1))
    return body.map((line) => {
      const cells = line.split(',').map((cell) => cell.trim())
      return Object.fromEntries(columns.map((col, idx) => [col, cells[idx] ?? '']))
    })
  }

  async function submitImport() {
    importing.value = true
    errorMessage.value = ''
    try {
      const parsed = parseAliasText(importText.value)
      if (!parsed.length) throw new Error('未解析到别名行，请按 船用名,站号,生效起始,生效截止 填写')
      importResult.value = await importStationAliases(parsed, importBatch.value)
      await reload()
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '别名导入失败'
    } finally {
      importing.value = false
    }
  }

  // ── 历史水样归属回执详情 ────────────────────────────────

  async function openReceipt(id: number | string) {
    showReceipt.value = true
    receiptLoading.value = true
    errorMessage.value = ''
    try {
      const payload = await loadSampleReceipt(Number(id))
      selectedSample.value = payload.entry
      receipt.value = payload.receipt
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '归属回执读取失败'
    } finally {
      receiptLoading.value = false
    }
  }

  function closeReceipt() {
    showReceipt.value = false
    selectedSample.value = null
    receipt.value = null
  }

  async function loadPanelData() {
    if (meta.key === 'station_register') {
      try {
        stationMapData.value = await loadStationMap()
      } catch { /* 面板数据可选加载 */ }
    }
    if (meta.key === 'red_tide_alert') {
      try {
        redTideData.value = await loadRedTidePanel()
        const risk = redTideData.value?.overall_risk
        redTideRisk.value = risk === '高' ? 'high' : risk === '中' ? 'medium' : 'low'
      } catch { /* 面板数据可选加载 */ }
    }
  }

  let requestNumber = 0
  async function reload() {
    const current = ++requestNumber
    errorMessage.value = ''
    try {
      const payload = await listEntries(meta.key, filters.value)
      if (current !== requestNumber) return
      rows.value = payload.items
      total.value = payload.total
    } catch (error) {
      if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
    }
  }

  onMounted(() => {
    reload()
    loadPanelData()
  })

  return {
    meta,
    rows,
    total,
    errorMessage,
    filters,
    filterFields,
    showCreate,
    creating,
    createValues,
    stationMapData,
    redTideData,
    redTideRisk,
    stats,
    stationChains,
    statusSummary,
    extractCrossLinks,
    resetFilters,
    exportRows,
    openCreate,
    submitCreate,
    runAction,
    reload,
    isAliasModule,
    isArchiveModule,
    aliasColumns: ALIAS_COLUMNS,
    showImport,
    importing,
    importText,
    importBatch,
    importResult,
    openImport,
    submitImport,
    showReceipt,
    receiptLoading,
    selectedSample,
    receipt,
    openReceipt,
    closeReceipt,
  }
}
