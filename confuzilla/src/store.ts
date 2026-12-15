import {
  constants,
  copyFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  writeFileSync,
} from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { randomUUID } from 'node:crypto'
import { z } from 'zod'

const Status = z.enum(['todo', 'in_progress', 'done'])
const Comment = z.object({
  id: z.string(),
  author: z.string(),
  text: z.string(),
  createdAt: z.string(),
})
const Issue = z.object({
  id: z.string(),
  title: z.string(),
  description: z.string(),
  status: Status,
  labels: z.array(z.string()),
  pageIds: z.array(z.string()),
  comments: z.array(Comment),
})
const Page = z.object({
  id: z.string(),
  title: z.string(),
  body: z.string(),
  issueIds: z.array(z.string()),
})
const Data = z.object({ issues: z.array(Issue), pages: z.array(Page) })
type IssueStatus = z.infer<typeof Status>

const seedFile = fileURLToPath(new URL('../data/seed.json', import.meta.url))
const stateFile = process.env.CONFUZILLA_DATA_FILE
  ? process.env.CONFUZILLA_DATA_FILE
  : fileURLToPath(new URL('../data/state.json', import.meta.url))

function readData() {
  if (!existsSync(stateFile)) {
    mkdirSync(dirname(stateFile), { recursive: true })
    try {
      copyFileSync(seedFile, stateFile, constants.COPYFILE_EXCL)
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error
    }
  }
  return Data.parse(JSON.parse(readFileSync(stateFile, 'utf8')))
}

// For the single local server instance used in the workshop. Atomic replacement
// avoids partial JSON on interruption; concurrent processes are not supported.
function writeData(data: z.infer<typeof Data>) {
  const validated = Data.parse(data)
  const temporary = stateFile + '.tmp-' + randomUUID()
  writeFileSync(temporary, JSON.stringify(validated, null, 2) + '\n', 'utf8')
  renameSync(temporary, stateFile)
}

function requireIssue(data: z.infer<typeof Data>, id: string) {
  const issue = data.issues.find((item) => item.id === id)
  if (!issue) throw new Error('Nie znaleziono zadania: ' + id)
  return issue
}

export const store = {
  searchIssues(query: string) {
    const term = query.toLocaleLowerCase('pl')
    return readData()
      .issues.filter((issue) =>
        [issue.id, issue.title, issue.description, ...issue.labels].some((text) =>
          text.toLocaleLowerCase('pl').includes(term)
        )
      )
      .slice(0, 50)
  },
  getIssue(id: string) {
    const data = readData()
    return requireIssue(data, id)
  },
  searchPages(query: string) {
    const term = query.toLocaleLowerCase('pl')
    return readData()
      .pages.filter((page) =>
        [page.id, page.title, page.body].some((text) => text.toLocaleLowerCase('pl').includes(term))
      )
      .slice(0, 50)
  },
  getPage(id: string) {
    const page = readData().pages.find((item) => item.id === id)
    if (!page) throw new Error('Nie znaleziono dokumentu: ' + id)
    return page
  },
  setStatus(id: string, status: IssueStatus) {
    const data = readData()
    const issue = requireIssue(data, id)
    issue.status = Status.parse(status)
    writeData(data)
    return issue
  },
  addComment(id: string, author: string, text: string) {
    const data = readData()
    const issue = requireIssue(data, id)
    const comment = { id: randomUUID(), author, text, createdAt: new Date().toISOString() }
    issue.comments.push(comment)
    writeData(data)
    return comment
  },
  catalog() {
    const data = readData()
    return {
      issues: data.issues.map(({ id, title, pageIds }) => ({ id, title, pageIds })),
      pages: data.pages.map(({ id, title, issueIds }) => ({ id, title, issueIds })),
    }
  },
}
