/**
 * SchemaBrowser(W1-P3-06 G) — 목업 API로 마운트: 표·열 나무, 탭 4개, 실행한 SQL·pandas, insert-sql·insert-column 이벤트.
 */
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import SchemaBrowser from './SchemaBrowser.vue'
import { createMockSchemaApi } from '@/api/schemaApi'

async function mounted() {
  const w = mount(SchemaBrowser, { props: { api: createMockSchemaApi() } })
  await new Promise((r) => setTimeout(r, 80))
  await flushPromises()
  await new Promise((r) => setTimeout(r, 80))
  await flushPromises()
  return w
}

describe('SchemaBrowser', () => {
  it('표 목록과 bronze.trace 열·jsonb 키, 첫 화면 = head 결과', async () => {
    const w = await mounted()
    expect(w.find('[data-testid="sb-table-bronze.trace"]').exists()).toBe(true)
    expect(w.find('[data-testid="sb-table-ops.alert"]').exists()).toBe(true)
    expect(w.find('[data-testid="sb-col-bronze.trace-value"]').text()).toBe('value')
    expect(w.find('[data-testid="sb-key-bronze.trace-record.sensor_name"]').exists()).toBe(true)
    expect(w.find('[data-testid=sb-empty-schemas]').text()).toContain('gold · silver')
    expect(w.find('[data-testid=sb-tab-head]').classes()).toContain('on')
    expect(w.findAll('[data-testid=sb-grid] tbody tr')).toHaveLength(10)
    expect(w.find('[data-testid=sb-sql]').text()).toContain('ORDER BY received_ts DESC LIMIT 10')
    expect(w.find('[data-testid=sb-pandas]').text()).toContain('.head(10)')
    expect(w.find('[data-testid=sb-note]').text()).toContain('MSSQL')
  })
  it('탭 info·describe·value_counts 결과 표', async () => {
    const w = await mounted()
    await w.find('[data-testid=sb-tab-info]').trigger('click'); await new Promise((r) => setTimeout(r, 60)); await flushPromises()
    expect(w.find('[data-testid=sb-grid] thead').text()).toContain('Non-Null Count')
    expect(w.find('[data-testid=sb-pandas]').text()).toContain('df.info()')
    await w.find('[data-testid=sb-tab-describe]').trigger('click'); await new Promise((r) => setTimeout(r, 60)); await flushPromises()
    expect(w.findAll('[data-testid=sb-grid] tbody tr').map((r) => r.find('td').text())).toEqual(['count', 'mean', 'std', 'min', '25%', '50%', '75%', 'max'])
    await w.find('[data-testid=sb-tab-value_counts]').trigger('click'); await new Promise((r) => setTimeout(r, 60)); await flushPromises()
    expect(w.find('[data-testid=sb-grid] thead').text()).toContain('proportion')
    expect(w.find('[data-testid=sb-pandas]').text()).toContain('value_counts()')
  })
  it('열 클릭 → insert-column(이름 또는 jsonb 식), SQL 창에 넣기 → insert-sql(실행 SQL)', async () => {
    const w = await mounted()
    await w.find('[data-testid="sb-col-bronze.trace-value"]').trigger('click')
    await w.find('[data-testid="sb-key-bronze.trace-record.sensor_name"]').trigger('click')
    expect(w.emitted('insert-column')).toEqual([['value'], ["record ->> 'sensor_name'"]])
    await w.find('[data-testid=sb-insert-sql]').trigger('click')
    const sql = w.emitted('insert-sql')![0]![0] as string
    expect(sql).toBe(w.find('[data-testid=sb-sql]').text())
    expect(sql.startsWith('SELECT ')).toBe(true)
  })
  it('분포 → 숫자 열은 describe, 글자 열은 value_counts', async () => {
    const w = await mounted()
    await w.find('[data-testid="sb-dist-bronze.trace-value"]').trigger('click'); await new Promise((r) => setTimeout(r, 80)); await flushPromises()
    expect(w.find('[data-testid=sb-tab-describe]').classes()).toContain('on')
    expect(w.find('[data-testid=sb-pandas]').text()).toContain('df["value"].describe()')
    await w.find('[data-testid="sb-dist-bronze.trace-equipment_id"]').trigger('click'); await new Promise((r) => setTimeout(r, 80)); await flushPromises()
    expect(w.find('[data-testid=sb-tab-value_counts]').classes()).toContain('on')
    expect(w.findAll('[data-testid=sb-grid] tbody tr')).toHaveLength(8)
  })
  it('표 전환 — ops.alert는 at_ts 내림차순', async () => {
    const w = await mounted()
    await w.find('[data-testid="sb-open-ops.alert"]').trigger('click'); await new Promise((r) => setTimeout(r, 60)); await flushPromises()
    expect(w.find('[data-testid=sb-sql]').text()).toContain('FROM ops.alert WHERE run_id = \'live\' ORDER BY at_ts DESC')
  })
})
