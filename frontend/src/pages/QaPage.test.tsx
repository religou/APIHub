import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type { Citation } from '../api/qa'
import { renderAnswer } from './QaPage'

const refund: Citation = {
  id: 7,
  method: 'POST',
  path: '/orders/{id}/refund',
  name: '申请退款',
  deprecated: false,
  system: { id: 1, name: '订单系统' },
  group: { id: 1, name: '退款' },
}

function show(text: string, citations: Citation[]) {
  render(<MemoryRouter><p data-testid="answer">{renderAnswer(text, citations)}</p></MemoryRouter>)
  return screen.getByTestId('answer')
}

describe('renderAnswer', () => {
  it('turns citation markers into links to the API', () => {
    const p = show('请调用 [[7]] 发起退款。', [refund])

    const link = screen.getByRole('link')
    expect(link).toHaveAttribute('href', '/apis/7')
    expect(link).toHaveTextContent('POST /orders/{id}/refund')
    expect(p).toHaveTextContent('请调用 POST /orders/{id}/refund 发起退款。')
  })

  it('drops markers that are not among the citations', () => {
    const p = show('请调用 [[7]] 或 [[99]]。', [refund])

    expect(screen.getAllByRole('link')).toHaveLength(1)
    expect(p.textContent).not.toContain('[[99]]')
  })

  it('leaves plain text untouched', () => {
    expect(show('没有找到相关接口', []).textContent).toBe('没有找到相关接口')
  })
})
