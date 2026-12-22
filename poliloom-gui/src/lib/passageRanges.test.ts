import { describe, expect, it } from 'vitest'
import { passage } from '@/test/factories'
import { passageRanges, sourceTextNodes } from './passageRanges'

describe('archived passage coordinates', () => {
  it('resolves only the cited occurrence and spans inline elements using UTF-16 offsets', () => {
    const page = new DOMParser().parseFromString(
      '<p>Born here.</p> <span hidden>Born here.</span>' +
        '<script>text</script><style>text</style><noscript>text</noscript><template>text</template>' +
        '<p>🌍Born <b>here.</b></p>',
      'text/html',
    )
    const last = page.querySelector('p:last-child')!
    // Browsers can split a long run of text into adjacent nodes while parsing.
    const start = last.firstChild as Text
    start.splitText(2)
    const ranges = passageRanges(sourceTextNodes(page), [
      { ...passage('last', 'Born here.', 3), start_offset: 2, end_node: 4, end_offset: 5 },
      passage('hidden', 'Born here.', 2),
    ])
    expect(ranges.map(String)).toEqual(['Born here.', 'Born here.'])
    expect(ranges[0].startContainer).toBe(start)
    expect(ranges[1].startContainer).toBe(page.querySelector('[hidden]')!.firstChild)
  })

  it('skips invalid ranges without searching for matching text or losing valid citations', () => {
    const page = new DOMParser().parseFromString('<p>Here</p><p>There</p>', 'text/html')
    const ranges = passageRanges(sourceTextNodes(page), [
      passage('missing', 'Here', 3),
      { ...passage('negative', 'Here'), start_offset: -1 },
      { ...passage('past-end', 'Here'), end_offset: 5 },
      { ...passage('backwards', 'Here', 1), end_node: 0 },
      passage('valid', 'There', 1),
    ])
    expect(ranges.map(String)).toEqual(['There'])
  })
})
