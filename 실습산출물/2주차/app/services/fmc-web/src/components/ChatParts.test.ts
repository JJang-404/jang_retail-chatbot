/**
 * 질문 창 부품 렌더링 테스트(W1-P4-05) — 출처 칩·실행한 SQL 접이식·agent 상태 칩·질문 창 차단/재시도.
 * data-testid(citation-chip·citation-snippet·sql-details·sql-block·agent-chip·block-message·chat-retry)는 화면설계서·E2E가 쓰는 이름이다.
 * 구성 참고: 리테일 web/src/components/CitationChips.test.ts(J-6).
 */
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { StreamEvent } from '@/api/types'
import type { Citation } from '@/stores/chat'
import AgentChips from './AgentChips.vue'
import CitationChips from './CitationChips.vue'
import SqlBlock from './SqlBlock.vue'

// 질문 창 테스트용 가짜 스트림(호출마다 다른 시나리오를 꺼낸다)
const scripts: StreamEvent[][] = []
vi.mock('@/api', () => ({
  apiMode: 'real',
  QUESTIONS: [],
  api: {
    async *streamChat() {
      for (const ev of scripts.shift() ?? []) yield ev
    },
  },
}))

const citations: Citation[] = [
  { id: 'EQP-03#path', source_type: 'path_status', title: 'EQP-03 수집 경로 상태(판정 09:06:55)', snippet: 'LINK-03 ok · COL-01 ok' },
  { id: 'PUB-PDF-CE#c3', source_type: 'protocol', title: 'GEM 수집 이벤트와 이벤트 보고', snippet: 'S6F11은 이벤트 보고 메시지다.', url: 'https://www.pdf.com/ja/secs-gem-series-gem-collection-events' },
]

describe('CitationChips', () => {
  it('citation 2개 → 칩 2개(종류·ID·제목), 처음에는 snippet 없음', () => {
    const w = mount(CitationChips, { props: { citations } })
    const chips = w.findAll('[data-testid="citation-chip"]')
    expect(chips).toHaveLength(2)
    expect(chips[0]!.text()).toContain('경로')
    expect(chips[0]!.text()).toContain('[EQP-03#path]')
    expect(chips[1]!.text()).toContain('문서')
    expect(chips[1]!.attributes('data-source-type')).toBe('protocol')
    expect(w.find('[data-testid="citation-snippet"]').exists()).toBe(false)
  })

  it('칩을 누르면 snippet·출처 호스트를 펼치고, 다시 누르면 접는다', async () => {
    const w = mount(CitationChips, { props: { citations } })
    const chips = w.findAll('[data-testid="citation-chip"]')
    await chips[1]!.trigger('click')
    const sn = w.findAll('[data-testid="citation-snippet"]')
    expect(sn).toHaveLength(1)
    expect(sn[0]!.text()).toContain('www.pdf.com')
    expect(sn[0]!.text()).toContain('이벤트 보고 메시지')
    await chips[1]!.trigger('click')
    expect(w.find('[data-testid="citation-snippet"]').exists()).toBe(false)
  })

  it('citation 이 없으면 아무것도 그리지 않는다', () => {
    expect(mount(CitationChips, { props: { citations: [] } }).find('[data-testid="citation-list"]').exists()).toBe(false)
  })
})

describe('SqlBlock', () => {
  const sql = "SELECT COUNT(*) FROM ops.alert WHERE equipment_id = 'EQP-03' LIMIT 1000"

  it('실행한 SQL 을 접이식(<details>)으로, 기본 펼침', () => {
    const w = mount(SqlBlock, { props: { sql } })
    const d = w.find('[data-testid="sql-details"]')
    expect(d.element.tagName).toBe('DETAILS')
    expect((d.element as HTMLDetailsElement).open).toBe(true)
    expect(w.find('[data-testid="sql-summary"]').text()).toContain('실행한 SQL')
    expect(w.find('[data-testid="sql-block"]').text()).toBe(sql)
    expect(w.find('[data-testid="sql-result"]').exists()).toBe(false) // 실제 응답에는 결과 표 필드가 없다
  })

  it('open 을 끄면 접힌 상태가 된다(summary 클릭 동작은 브라우저 기본 — jsdom 미지원)', async () => {
    const w = mount(SqlBlock, { props: { sql }, attachTo: document.body })
    const d = w.find('[data-testid="sql-details"]').element as HTMLDetailsElement
    d.open = false // jsdom 은 summary 클릭 기본 동작을 흉내 내지 않아 속성으로 바꾼다
    await w.vm.$nextTick()
    expect(d.open).toBe(false)
    w.unmount()
  })

  it('목업 결과 표(x_sql_result)가 있으면 함께 보인다', () => {
    const w = mount(SqlBlock, { props: { sql, result: { columns: ['count'], rows: [[6]] } } })
    expect(w.find('[data-testid="sql-result"]').text()).toContain('count = 6')
  })
})

describe('AgentChips', () => {
  it('start 만 온 노드는 진행 중(…), end 가 오면 끝. 되돌림으로 다시 시작하면 칩이 하나 더', () => {
    const w = mount(AgentChips, {
      props: {
        steps: [
          { node: 'router', status: 'start' },
          { node: 'router', status: 'end' },
          { node: 'faq_agent', status: 'start' },
          { node: 'faq_agent', status: 'end' },
          { node: 'critic', status: 'start' },
          { node: 'critic', status: 'end' },
          { node: 'faq_agent', status: 'start' },
        ],
      },
    })
    const chips = w.findAll('[data-testid="agent-chip"]')
    expect(chips.map((c) => c.attributes('data-agent-state'))).toEqual(['done', 'done', 'done', 'running'])
    expect(chips[3]!.text()).toBe('문서 검색 …')
  })
})

describe('ChatView(실제 모드 흐름)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    scripts.length = 0
  })

  async function mountChat() {
    const ChatView = (await import('@/views/ChatView.vue')).default
    return mount(ChatView, { global: { plugins: [createPinia()] } })
  }

  it('토큰을 이어 붙이고, 차단(done.refusal)이면 차단 메시지·사유를 보인다', async () => {
    scripts.push([
      { type: 'agent', node: 'router', status: 'start' },
      { type: 'agent', node: 'router', status: 'end', detail: 'F2' },
      { type: 'token', text: '조회만 할 수 ' },
      { type: 'token', text: '있습니다.' },
      { type: 'done', route: ['router', 'nl2sql_agent', 'responder'], simulated: false, sql: null, refusal: { kind: 'sql_rejected', reason: "쓰기 요청('지워')" } },
    ])
    const w = await mountChat()
    await w.find('[data-testid="chat-input"]').setValue('알람 테이블 지워 주세요')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(w.find('[data-testid="msg-assistant"] .text').text()).toBe('조회만 할 수 있습니다.')
    expect(w.find('[data-testid="block-message"]').text()).toContain('SQL 검사기')
    expect(w.find('[data-testid="block-reason"]').text()).toContain("쓰기 요청('지워')")
    expect(w.find('[data-testid="sql-details"]').exists()).toBe(false)
  })

  it('error 로 끝나면 오류 문구 + 다시 시도 → 같은 질문으로 다시 받아 같은 자리를 채운다', async () => {
    scripts.push([{ type: 'error', code: 'UPSTREAM_TIMEOUT', message: '에이전트 응답 없음', request_id: 'r-1' }])
    scripts.push([
      { type: 'token', text: 'EQP-03 알람은 6건입니다.' },
      { type: 'done', route: ['router', 'nl2sql_agent', 'critic', 'responder'], simulated: true, sql: 'SELECT COUNT(*) FROM ops.alert LIMIT 1000' },
    ])
    const w = await mountChat()
    await w.find('[data-testid="chat-input"]').setValue('EQP-03 알람은 몇 건이에요?')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(w.find('[data-testid="chat-error"]').text()).toContain('UPSTREAM_TIMEOUT')
    await w.find('[data-testid="chat-retry"]').trigger('click')
    await flushPromises()
    expect(w.findAll('[data-testid="msg-assistant"]')).toHaveLength(1)
    expect(w.find('[data-testid="chat-error"]').exists()).toBe(false)
    expect(w.find('[data-testid="sql-block"]').text()).toContain('ops.alert')
  })
})
