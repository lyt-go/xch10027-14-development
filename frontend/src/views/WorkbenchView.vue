<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button
          v-if="isAliasModule"
          class="btn"
          data-testid="open-alias-import"
          type="button"
          @click="openImport"
        >
          导入船用名别名
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>
    <!-- 跨模块数据看板: 仅特定模块展示 -->
    <div v-if="meta.key === 'station_register'" class="dashboard-panel">
      <h3 class="dash-title">海洋监测数据看板</h3>
      <div class="cross-chain-grid">
        <article class="chain-card" v-for="(chain, idx) in stationChains" :key="idx">
          <strong class="chain-label">{{ chain.label }}</strong>
          <span class="chain-value">{{ chain.value }}</span>
          <span class="chain-detail">{{ chain.detail }}</span>
        </article>
      </div>
    </div>
    <!-- 赤潮预警面板 -->
    <div v-if="meta.key === 'red_tide_alert'" class="redtide-panel">
      <h3 class="dash-title">赤潮预警实时状态</h3>
      <div class="redtide-header-bar">
        <div class="risk-badge" :class="redTideRisk">
          <span>总体风险: <strong>{{ redTideRisk === 'high' ? '高' : redTideRisk === 'medium' ? '中' : '低' }}</strong></span>
        </div>
        <span>活跃预警: <strong>{{ redTideData?.active_count ?? 0 }}</strong> / 总数: <strong>{{ redTideData?.total_alerts ?? 0 }}</strong></span>
      </div>
      <div v-if="redTideData?.risk_areas?.length" class="redtide-list">
        <article v-for="(area, idx) in redTideData.risk_areas" :key="idx" class="redtide-card" :class="area.severity === '严重' ? 'severe' : 'warning'">
          <div class="rt-area">
            <strong>{{ area.area }}</strong>
            <span class="rt-severity">{{ area.severity }}</span>
          </div>
          <span>藻种: {{ area.species }} | 密度: {{ area.density }}</span>
          <span>面积: {{ area.area_km2 }} | 持续: {{ area.days }}天</span>
          <span>水质记录: {{ area.quality_records }} | 营养盐: {{ area.nutrient_records }}</span>
        </article>
      </div>
    </div>
    <!-- 站点地图面板 -->
    <div v-if="meta.key === 'station_register'" class="station-map-panel">
      <h3 class="dash-title">监测站点分布地图</h3>
      <div class="station-map-grid">
        <article v-for="station in stationMapData?.stations" :key="station.station_id" class="station-card" :class="station.status === '运行中' ? 'active' : station.status === '已建站' ? 'built' : 'pending'">
          <div class="station-card-head">
            <strong>{{ station.station_name }}</strong>
            <span class="station-status-tag">{{ station.status }}</span>
          </div>
          <span class="station-coords">{{ station.coords || '未设置坐标' }}</span>
          <span>{{ station.sea_area }} | {{ station.station_type }}</span>
          <div class="station-data-grid">
            <span>水质: {{ station.water_quality }}</span>
            <span>营养盐: {{ station.nutrient }}</span>
            <span>海流: {{ station.current }}</span>
            <span>海气: {{ station.meteo }}</span>
            <span>设备: {{ station.equipment }}</span>
            <span>浮游: {{ station.plankton }}</span>
            <span>底栖: {{ station.benthos }}</span>
            <span>沉积: {{ station.sediment }}</span>
          </div>
          <span class="data-complete">数据完备度: {{ station.data_completeness }}</span>
          <span v-if="station.red_tide_risk" class="red-tide-warn">赤潮风险</span>
        </article>
      </div>
    </div>
    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>
    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>
    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form><div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块链接</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="cross-links-cell"><span class="cross-link-tag" v-for="(link, lk) in extractCrossLinks(row)" :key="String(lk)">{{ link }}</span></td>
          <td class="row-actions">
            <button
              v-if="isArchiveModule"
              class="link receipt-link"
              type="button"
              :data-testid="`receipt-${row.id}`"
              @click="openReceipt(row.id)"
            >
              归属回执
            </button>
            <button
              v-for="action in availableActions(row)"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 船用名别名批量导入：重复行幂等去重，不复制别名归属 -->
    <div v-if="isAliasModule && showImport" class="modal-backdrop" data-testid="alias-import-modal">
      <form class="modal wide" @submit.prevent="submitImport">
        <h3>导入带有效期的船用名别名</h3>
        <p class="modal-hint">
          每行一条：{{ aliasColumns.join('、') }}。同一船用名+站号+有效期重复导入只做幂等确认；
          同船用名有效期重叠到不同站号会标记归属冲突。
        </p>
        <label class="create-field">
          <span>导入批次</span>
          <input v-model="importBatch" data-testid="alias-import-batch" placeholder="如 B06" />
        </label>
        <label class="create-field">
          <span>别名行（CSV 文本）</span>
          <textarea
            v-model="importText"
            data-testid="alias-import-text"
            rows="8"
            class="import-textarea"
          ></textarea>
        </label>
        <div v-if="importResult" class="import-result" data-testid="alias-import-result">
          <span>新增 {{ importResult.imported }} 条</span>
          <span>重复跳过 {{ importResult.duplicated }} 条</span>
          <span>无效 {{ importResult.invalid }} 条</span>
          <span :class="{ 'conflict-flag': importResult.conflicts > 0 }">归属冲突 {{ importResult.conflicts }} 条</span>
          <ul v-if="importResult.errors.length" class="import-errors">
            <li v-for="(err, idx) in importResult.errors" :key="idx">{{ err }}</li>
          </ul>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="showImport = false">关闭</button>
          <button class="btn primary" data-testid="submit-alias-import" type="submit" :disabled="importing">
            {{ importing ? '导入中…' : '确认导入' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 历史水样归属回执详情：重新打开后继续办理原申请，不另建水样 -->
    <div v-if="isArchiveModule && showReceipt" class="modal-backdrop" data-testid="receipt-modal">
      <div class="modal wide">
        <h3>历史水样归属回执 · {{ selectedSample?.水样编号 ?? '' }}</h3>
        <p v-if="receiptLoading" class="modal-hint">正在读取归属回执…</p>
        <template v-else-if="receipt">
          <div class="receipt-head">
            <span class="receipt-tag" :class="receipt.归属冲突 ? 'tag-conflict' : 'tag-ok'">
              {{ receipt.归属冲突 ? '归属冲突·待两站核实' : '归属已裁定' }}
            </span>
            <span>原始采样时刻：<strong>{{ receipt.采样时刻 }}</strong></span>
            <span>唯一生效站号：<strong>{{ receipt.生效站号 }}</strong></span>
            <span>实际接办站：<strong>{{ receipt.实际接办站 }}</strong></span>
          </div>
          <p class="modal-hint">{{ receipt.裁定理由 }}</p>
          <div class="receipt-section">
            <h4>原签证据（人工预签）</h4>
            <p>
              预签站号：{{ receipt.原签证据.预签站号 || '—' }} ｜
              取样单：{{ receipt.原签证据.预签材料 || '—' }} ｜
              已受理：{{ receipt.原签证据.已受理 ? '是' : '否' }} ｜
              <strong :class="receipt.可沿用预签泊位证据 ? 'tag-ok' : 'tag-conflict'">
                可沿用预签泊位证据：{{ receipt.可沿用预签泊位证据 ? '是' : '否' }}
              </strong>
            </p>
          </div>
          <div class="receipt-section">
            <h4>覆盖采样当日的别名证据行（两站均具复核资格）</h4>
            <table class="data-table receipt-table">
              <thead>
                <tr><th>站号</th><th>有效期</th><th>来源材料</th><th>值班站</th><th>回查理由</th></tr>
              </thead>
              <tbody>
                <tr v-for="line in receipt.别名证据行" :key="line.alias_id">
                  <td>{{ line.站号 }}</td>
                  <td>{{ line.生效起始 }} 至 {{ line.生效截止 }}</td>
                  <td>{{ line.来源材料 || '—' }}</td>
                  <td>{{ line.值班站 || '—' }}</td>
                  <td class="reason-cell">{{ line.回查理由 }}</td>
                </tr>
                <tr v-if="!receipt.别名证据行.length"><td colspan="5" class="empty-state">无覆盖采样当日的别名行</td></tr>
              </tbody>
            </table>
          </div>
          <div v-if="receipt.未覆盖别名行.length" class="receipt-section">
            <h4>不覆盖采样时刻的别名行（不得据此改站）</h4>
            <ul class="reason-list">
              <li v-for="line in receipt.未覆盖别名行" :key="line.alias_id">
                {{ line.站号 }} {{ line.生效起始 }} 至 {{ line.生效截止 }}：{{ line.回查理由 }}
              </li>
            </ul>
          </div>
          <div v-if="verifyRecords.length" class="receipt-section">
            <h4>两站核实记录</h4>
            <ul class="reason-list">
              <li v-for="(item, idx) in verifyRecords" :key="idx">
                {{ item.站号 }}：{{ item.核实结论 }}
              </li>
            </ul>
          </div>
          <div class="page-actions">
            <button class="btn" type="button" @click="closeReceipt">关闭</button>
            <template v-if="selectedSample && selectedSample.status !== '已补登记'">
              <button
                v-if="['归属冲突', '两站核实'].includes(String(selectedSample.status))"
                class="btn"
                type="button"
                data-testid="receipt-verify"
                @click="runAction('两站核实', selectedSample)"
              >
                两站核实取样单
              </button>
              <span v-else class="tag-ok done-badge">无归属冲突，无需两站核实</span>
              <button
                class="btn primary"
                type="button"
                data-testid="receipt-reregister"
                @click="runAction('正式补登记', selectedSample)"
              >
                继续正式补登记
              </button>
            </template>
            <span v-else class="tag-ok done-badge">已正式补登记，沿用原申请</span>
          </div>
        </template>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useWorkbench } from '@/composables/useWorkbench'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()

const {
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
  isAliasModule,
  isArchiveModule,
  aliasColumns,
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
  reload,
} = useWorkbench(props.moduleKey)

// 历史水样按当前状态只呈现可执行动作，已办妥的申请不再排入未处理动作。
function availableActions(row: EntryRow): string[] {
  if (!isArchiveModule) return meta.actions
  const status = String(row.status)
  if (status === '预签受理') return ['申请补登记', '正式补登记']
  if (status === '归属冲突') return ['两站核实']
  if (status === '两站核实') return ['正式补登记']
  return []
}

const verifyRecords = computed<{ 站号: string; 核实结论: string }[]>(() => {
  const records = selectedSample.value?.核实记录
  return Array.isArray(records) ? records as { 站号: string; 核实结论: string }[] : []
})
</script>

<style scoped>
.dashboard-panel,
.redtide-panel,
.station-map-panel {
  background: linear-gradient(135deg, #e8f4fd 0%, #f0f8ff 100%);
  border: 1px solid #bdd7ee;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.dash-title {
  margin: 0 0 12px;
  font-size: 15px;
  color: #1a5276;
  border-bottom: 2px solid #3498db;
  padding-bottom: 6px;
}
.cross-chain-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 10px;
}
.chain-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px 12px;
  border-left: 3px solid #3498db;
}
.chain-label {
  font-size: 13px;
  color: #555;
}
.chain-value {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: #1a5276;
  margin: 4px 0;
}
.chain-detail {
  font-size: 11px;
  color: #888;
}
.redtide-header-bar {
  display: flex;
  gap: 16px;
  margin-bottom: 10px;
  align-items: center;
}
.risk-badge {
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 13px;
}
.risk-badge.high { background: #fde8e8; color: #c0392b; border: 1px solid #e74c3c; }
.risk-badge.medium { background: #fef5e7; color: #e67e22; border: 1px solid #f39c12; }
.risk-badge.low { background: #e8f8f0; color: #27ae60; border: 1px solid #2ecc71; }
.redtide-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px;
}
.redtide-card {
  background: #fff;
  border-radius: 5px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.redtide-card.severe { border-left: 3px solid #e74c3c; }
.redtide-card.warning { border-left: 3px solid #f39c12; }
.rt-area { display: flex; justify-content: space-between; }
.rt-severity { font-size: 11px; padding: 1px 6px; border-radius: 3px; }
.severe .rt-severity { background: #fde8e8; color: #c0392b; }
.warning .rt-severity { background: #fef5e7; color: #e67e22; }
.station-map-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.station-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.station-card.active { border-left: 3px solid #27ae60; }
.station-card.built { border-left: 3px solid #3498db; }
.station-card.pending { border-left: 3px solid #95a5a6; }
.station-card-head { display: flex; justify-content: space-between; align-items: center; }
.station-status-tag {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
}
.active .station-status-tag { background: #e8f8f0; color: #27ae60; }
.built .station-status-tag { background: #e8f4fd; color: #3498db; }
.pending .station-status-tag { background: #f5f5f5; color: #7f8c8d; }
.station-coords { color: #888; font-size: 11px; }
.station-data-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 2px 6px;
  font-size: 10px;
  color: #666;
}
.data-complete { color: #3498db; font-weight: 600; font-size: 11px; }
.red-tide-warn {
  background: #fde8e8;
  color: #c0392b;
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 10px;
  display: inline-block;
  width: fit-content;
}
.cross-link-tag {
  display: inline-block;
  background: #e8f4fd;
  color: #2980b9;
  font-size: 10px;
  padding: 1px 5px;
  margin: 1px 2px;
  border-radius: 3px;
  white-space: nowrap;
}
.cross-links-cell {
  max-width: 180px;
  overflow: hidden;
}
.cross-links-cell .cross-link-tag {
  display: block;
  margin: 1px 0;
}
.modal.wide {
  width: min(860px, 100%);
}
.modal-hint {
  font-size: 12px;
  color: #666;
  line-height: 1.6;
  margin: 6px 0 12px;
}
.import-textarea {
  width: 100%;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  border: 1px solid var(--border, #d6dde5);
  border-radius: 6px;
  padding: 8px;
  resize: vertical;
}
.import-result {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  background: #f4f8fb;
  border: 1px solid #d5e3ee;
  border-radius: 6px;
  padding: 8px 12px;
  font-size: 13px;
  margin-bottom: 12px;
}
.import-result .conflict-flag {
  color: #c0392b;
  font-weight: 700;
}
.import-errors {
  flex-basis: 100%;
  margin: 4px 0 0;
  padding-left: 18px;
  color: #c0392b;
  font-size: 12px;
}
.receipt-head {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  background: #f4f8fb;
  border: 1px solid #d5e3ee;
  border-radius: 6px;
  padding: 10px 12px;
  font-size: 13px;
  margin-bottom: 8px;
}
.receipt-tag {
  padding: 3px 10px;
  border-radius: 4px;
  font-size: 12px;
}
.tag-ok {
  color: #1e8449;
  background: #e8f8f0;
  border: 1px solid #a9dfbf;
}
.tag-conflict {
  color: #c0392b;
  background: #fde8e8;
  border: 1px solid #f5b7b1;
}
.receipt-section {
  margin-bottom: 14px;
}
.receipt-section h4 {
  margin: 0 0 6px;
  font-size: 13px;
  color: #1a5276;
}
.receipt-table .reason-cell,
.reason-list {
  font-size: 12px;
  color: #555;
  line-height: 1.6;
}
.receipt-link {
  font-weight: 700;
  margin-right: 8px;
}
.done-badge {
  align-self: center;
  padding: 4px 10px;
  border-radius: 4px;
  font-size: 12px;
}
</style>