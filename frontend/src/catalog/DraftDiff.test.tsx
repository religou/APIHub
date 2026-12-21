import { render, screen, within } from '@testing-library/react'
import type { ApiContent } from '../api/apis'
import DraftDiff from './DraftDiff'
import { diffContent } from './diff'

const published: ApiContent = {
  method: 'GET',
  path: '/orders/{id}',
  name: '查询订单',
  description: '按订单号查询',
  parameters: [{ name: 'id', location: 'path', required: true, type: 'string', description: '订单号' }],
  request_body: null,
  responses: [{ status: '200', description: '成功', content_type: 'application/json', schema: { type: 'object' }, example: null }],
  error_codes: [],
}

describe('diffContent', () => {
  it('marks only the fields that differ', () => {
    const draft = { ...published, name: '查询订单详情', error_codes: [{ code: 'NOT_FOUND', message: '', description: '' }] }

    const changed = diffContent(published, draft).filter((d) => d.changed).map((d) => d.field)

    expect(changed).toEqual(['name', 'error_codes'])
  })

  it('ignores key order inside nested objects', () => {
    const reordered = {
      ...published,
      parameters: [{ description: '订单号', type: 'string', required: true, location: 'path' as const, name: 'id' }],
    }

    expect(diffContent(published, reordered).some((d) => d.changed)).toBe(false)
  })

  it('treats a changed nested value as a change', () => {
    const draft = {
      ...published,
      responses: [{ ...published.responses[0], schema: { type: 'object', properties: { id: { type: 'string' } } } }],
    }

    expect(diffContent(published, draft).find((d) => d.field === 'responses')?.changed).toBe(true)
  })
})

describe('DraftDiff', () => {
  it('shows before and after for changed fields only', () => {
    render(<DraftDiff current={published} draft={{ ...published, name: '查询订单详情' }} />)

    const row = screen.getByTestId('diff-name')
    expect(within(row).getByText('查询订单')).toBeInTheDocument()
    expect(within(row).getByText('查询订单详情')).toBeInTheDocument()
    expect(screen.queryByTestId('diff-path')).not.toBeInTheDocument()
    expect(screen.getByText('路径')).toBeInTheDocument()
  })

  it('says so when nothing changed', () => {
    render(<DraftDiff current={published} draft={published} />)

    expect(screen.getByText('草稿与已发布内容完全相同')).toBeInTheDocument()
  })

  it('shows an emptied field as empty', () => {
    render(<DraftDiff current={published} draft={{ ...published, description: '' }} />)

    expect(within(screen.getByTestId('diff-description')).getByText('（空）')).toBeInTheDocument()
  })
})
