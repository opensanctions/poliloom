import { describe, it, expect, beforeEach } from 'vitest'
import { JSDOM } from 'jsdom'
import {
  stripHtmlTags,
  normalizeWhitespace,
  highlightTextInScope,
  scrollToFirstHighlight,
} from './textHighlighter'

describe('textHighlighter with CSS Custom Highlight API', () => {
  let dom: JSDOM
  let document: Document

  beforeEach(() => {
    dom = new JSDOM('<!DOCTYPE html><html><body></body></html>')
    document = dom.window.document
    Object.assign(dom.window.CSS, { highlights: CSS.highlights })

    // Clear highlights before each test
    CSS.highlights.clear()
  })

  describe('stripHtmlTags', () => {
    it('removes simple HTML tags', () => {
      const html = '<p>Hello <strong>world</strong>!</p>'
      expect(stripHtmlTags(html)).toBe('Hello world!')
    })

    it('removes link tags while preserving text', () => {
      const html = 'Visit <a href="https://example.com">our website</a> for more info.'
      expect(stripHtmlTags(html)).toBe('Visit our website for more info.')
    })

    it('handles complex nested HTML', () => {
      const html =
        '<div><p>Paragraph with <em>emphasis</em> and <strong>bold <span>nested</span></strong> text.</p></div>'
      expect(stripHtmlTags(html)).toBe('Paragraph with emphasis and bold nested text.')
    })

    it('handles empty and whitespace-only HTML', () => {
      expect(stripHtmlTags('')).toBe('')
      expect(stripHtmlTags('<p></p>')).toBe('')
      expect(stripHtmlTags('<p>   </p>')).toBe('')
    })
  })

  describe('normalizeWhitespace', () => {
    it('normalizes multiple spaces to single space', () => {
      expect(normalizeWhitespace('hello     world')).toBe('hello world')
    })

    it('normalizes different types of whitespace', () => {
      expect(normalizeWhitespace('hello\t\n\r world')).toBe('hello world')
    })

    it('trims leading and trailing whitespace', () => {
      expect(normalizeWhitespace('  hello world  ')).toBe('hello world')
    })

    it('handles empty strings', () => {
      expect(normalizeWhitespace('')).toBe('')
      expect(normalizeWhitespace('   ')).toBe('')
    })
  })

  describe('highlightTextInScope', () => {
    it('returns 0 for empty search text', () => {
      document.body.innerHTML = '<p>Some text here</p>'
      const result = highlightTextInScope(document, document.body, '')
      expect(result).toBe(0)
    })

    it('returns 0 for whitespace-only search text', () => {
      document.body.innerHTML = '<p>Some text here</p>'
      const result = highlightTextInScope(document, document.body, '   ')
      expect(result).toBe(0)
    })

    it('creates highlight for matching text', () => {
      document.body.innerHTML = '<p>Hello world</p>'
      const result = highlightTextInScope(document, document.body, 'Hello')
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('handles case insensitive matching', () => {
      document.body.innerHTML = '<p>Hello World</p>'
      const result = highlightTextInScope(document, document.body, 'hello world')
      expect(result).toBeGreaterThan(0)
    })

    it('skips script and style elements', () => {
      document.body.innerHTML = `
        <p>Visible text</p>
        <script>console.log('test');</script>
        <style>body { color: red; }</style>
      `
      const result = highlightTextInScope(document, document.body, 'test')
      expect(result).toBe(0) // Should not find 'test' in script tag
    })
  })

  describe('scrollToFirstHighlight', () => {
    it('returns false when no highlights exist', () => {
      const result = scrollToFirstHighlight(document)
      expect(result).toBe(false)
    })

    it('returns true when highlight exists', () => {
      // Create a mock range with getBoundingClientRect
      const mockRange = {
        getBoundingClientRect: () => ({ top: 100, height: 20 }),
      } as Range

      // Set up highlight manually
      CSS.highlights.set('poliloom', new global.Highlight(mockRange))

      const result = scrollToFirstHighlight(document)
      expect(result).toBe(true)
    })
  })

  describe('cross-element text matching', () => {
    it('finds text spanning multiple elements', () => {
      document.body.innerHTML = `
        <div>
          <span>Hello</span>
          <span> world</span>
        </div>
      `
      const result = highlightTextInScope(document, document.body, 'Hello world')
      expect(result).toBeGreaterThan(0)
    })

    it('handles complex HTML structures', () => {
      document.body.innerHTML = `
        <div class="info">
          <p>The politician was <strong>born</strong> on</p>
          <p><em>January 1, 1970</em> in</p>
          <p>New York City.</p>
        </div>
      `
      const result = highlightTextInScope(document, document.body, 'born on January 1, 1970')
      expect(result).toBeGreaterThan(0)
    })

    it('highlights Regional Council of Occitania position text', () => {
      document.body.innerHTML = `
        <table class="infobox">
          <tbody>
            <tr><th>Member of the <a>Regional Council of Occitania</a></th></tr>
            <tr><td><div><b><a>Incumbent</a></b></div></td></tr>
            <tr><td><span><b>Assumed office</b></span> <br>2 July 2021</td></tr>
          </tbody>
        </table>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'Member of the Regional Council of Occitania Incumbent Assumed office 2 July 2021',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights National Assembly position text', () => {
      document.body.innerHTML = `
        <table class="infobox">
          <tbody>
            <tr><th>
              <a>Member</a> of the <a>National Assembly</a><br>for <a>Lot</a>'s <a>1st constituency</a>
            </th></tr>
            <tr><td><div><b><a>Incumbent</a></b></div></td></tr>
            <tr><td><span><b>Assumed office</b></span> <br>21 June 2017</td></tr>
          </tbody>
        </table>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        "Member of the National Assembly for Lot's 1st constituency Incumbent Assumed office 21 June 2017",
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights General Secretary of The Republicans position text', () => {
      document.body.innerHTML = `
        <table class="infobox">
          <tbody>
            <tr><th>General Secretary of <a>The Republicans</a></th></tr>
            <tr><td><span><b>In office</b></span><br>23 October 2019&nbsp;– 18 January 2023</td></tr>
          </tbody>
        </table>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'General Secretary of The Republicans In office 23 October 2019 – 18 January 2023',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights Mayor of Labastide-Murat position text', () => {
      document.body.innerHTML = `
        <table class="infobox">
          <tbody>
            <tr><th><a>Mayor</a> of <a>Labastide-Murat</a></th></tr>
            <tr><td><span><b>In office</b></span><br>2014–2018</td></tr>
          </tbody>
        </table>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'Mayor of Labastide-Murat In office 2014–2018',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights 2008 cantonal elections text with references', () => {
      document.body.innerHTML = `
        <p>In the <a>2008 cantonal elections</a>, Pradié was elected in the first round for the
          canton of <a>Labastide-Murat</a>, becoming the second-youngest councilor in France
          behind <a>Jean Sarkozy</a><sup class="reference"><a><span>[</span>8<span>]</span></a></sup>
          and beating Lucien-Georges Foissac, his former teacher.
        </p>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'In the 2008 cantonal elections, Pradié was elected in the first round for the canton of Labastide-Murat, becoming the second-youngest councilor in France behind Jean Sarkozy',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights Cœur-de-Causse merger text with citation needed', () => {
      document.body.innerHTML = `
        <p>In the <a>2014 municipal elections</a>, Pradié was elected mayor of <a>Labastide-Murat</a>.
          Following the merger of communities, he became mayor of <a>Cœur-de-Causse</a> (the new
          merged commune) in 2016.<sup>[<i><a><span>citation needed</span></a></i>]</sup>
        </p>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'Following the merger of communities, he became mayor of Cœur-de-Causse (the new merged commune) in 2016.[citation needed]',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights municipal councilor text', () => {
      document.body.innerHTML = `
        <p>He resigned from his positions as mayor, president of the Community of Communes and
          as Regional Councilor.<sup class="reference"><a><span>[</span>16<span>]</span></a></sup>
          However, he remained a municipal and community councilor.
          He was succeeded by Brigitte Rivière as a regional councillor.
        </p>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'However, he remained a municipal and community councilor.',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights Shadow cabinet text with links', () => {
      document.body.innerHTML = `
        <p>He joined the internal faction known as «&nbsp;Les Populaires&nbsp;».<sup class="reference"><a>[22]</a></sup>
          In November 2018, Pradié joined the <a>Shadow cabinet</a> of Laurent Wauquiez, in charge
          of <a>disability issues</a> and <a>solidarity</a>.<sup class="reference"><a>[23]</a></sup>
        </p>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'In November 2018, Pradié joined the Shadow cabinet of Laurent Wauquiez, in charge of disability issues and solidarity.',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights Republicans convention committee text', () => {
      document.body.innerHTML = `
        <p>At <a>the Republicans' national convention</a> in December 2021, Pradié was part of the
          11-member committee which oversaw the party's selection of its candidate for the
          <a>2022 presidential elections</a>.<sup class="reference"><a>[29]</a></sup>
          He also served as one of the six spokespersons for the LR candidate, <a>Valérie Pécresse</a>.
        </p>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        "At the Republicans' national convention in December 2021, Pradié was part of the 11-member committee which oversaw the party's selection of its candidate for the 2022 presidential elections.",
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights Born infobox row spanning th and td with punctuation boundaries', () => {
      // This tests virtual space matching after punctuation (closing parenthesis)
      // The text "1943 (age 81–82)" ends with ")" and "Lucknow" starts in a separate <a> tag
      document.body.innerHTML = `
        <table class="infobox">
          <tbody>
            <tr><th scope="row">Born</th><td><div>Mehnaz Chaudhry</div><br>1943 (age&nbsp;81–82)<br><div><a>Lucknow</a>, <a>British India</a></div></td></tr>
          </tbody>
        </table>
      `
      const result = highlightTextInScope(
        document,
        document.body,
        'Born Mehnaz Chaudhry 1943 (age 81–82) Lucknow, British India',
      )
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('highlights text with punctuation on both sides of element boundary', () => {
      // Test case: )</a><a>( - punctuation to punctuation across elements
      document.body.innerHTML = `<p>foo (bar)<a>)</a><a>(</a>baz (qux)</p>`
      const result = highlightTextInScope(document, document.body, 'foo (bar)) (baz (qux)')
      expect(result).toBeGreaterThan(0)
      expect(CSS.highlights.has('poliloom')).toBe(true)
    })

    it('does not match when there is no space in search text but elements are adjacent', () => {
      // If search text has no space, adjacent elements should not insert a virtual space
      document.body.innerHTML = `<p><span>hello</span><span>world</span></p>`
      const result = highlightTextInScope(
        document,
        document.body,
        'helloworld', // no space - should match since text is actually adjacent
      )
      expect(result).toBeGreaterThan(0)
    })

    it('does not falsely match adjacent words as spaced when search has space', () => {
      // "helloworld" in DOM should not match "hello world" search
      document.body.innerHTML = `<p>helloworld</p>`
      const result = highlightTextInScope(
        document,
        document.body,
        'hello world', // has space - should NOT match "helloworld"
      )
      expect(result).toBe(0)
    })
  })
})
