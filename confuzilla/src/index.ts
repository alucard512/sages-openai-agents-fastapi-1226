import { McpServer } from '@modelcontextprotocol/server'
import { StdioServerTransport } from '@modelcontextprotocol/server/stdio'
import { z } from 'zod'
import { store } from './store.ts'

const server = new McpServer({ name: 'confuzilla', version: '0.1.0' })
const id = z.string().trim().min(1).max(100).describe('Identyfikator zadania lub dokumentu.')
const query = z
  .string()
  .trim()
  .max(200)
  .default('')
  .describe('Fraza; pusty tekst zwraca dostępne rekordy.')

function result(action: () => unknown) {
  try {
    return { content: [{ type: 'text' as const, text: JSON.stringify(action(), null, 2) }] }
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Nieznany błąd'
    return { content: [{ type: 'text' as const, text: message }], isError: true }
  }
}

server.registerTool(
  'search_issues',
  {
    description: 'Szukaj przykładowych zadań po treści, identyfikatorze lub etykiecie.',
    inputSchema: z.object({ query }),
    annotations: { readOnlyHint: true },
  },
  ({ query }) => result(() => store.searchIssues(query))
)

server.registerTool(
  'get_issue',
  {
    description: 'Odczytaj zadanie wraz z identyfikatorami powiązanych dokumentów i komentarzami.',
    inputSchema: z.object({ id }),
    annotations: { readOnlyHint: true },
  },
  ({ id }) => result(() => store.getIssue(id))
)

server.registerTool(
  'search_pages',
  {
    description: 'Szukaj przykładowej dokumentacji po treści lub identyfikatorze.',
    inputSchema: z.object({ query }),
    annotations: { readOnlyHint: true },
  },
  ({ query }) => result(() => store.searchPages(query))
)

server.registerTool(
  'get_page',
  {
    description: 'Odczytaj dokument i identyfikatory powiązanych zadań.',
    inputSchema: z.object({ id }),
    annotations: { readOnlyHint: true },
  },
  ({ id }) => result(() => store.getPage(id))
)

server.registerTool(
  'set_issue_status',
  {
    description: 'Zapisz status jednego przykładowego zadania.',
    inputSchema: z.object({ id, status: z.enum(['todo', 'in_progress', 'done']) }),
    annotations: { readOnlyHint: false },
  },
  ({ id, status }) => result(() => store.setStatus(id, status))
)

server.registerTool(
  'add_issue_comment',
  {
    description: 'Dodaj komentarz lub handoff do przykładowego zadania.',
    inputSchema: z.object({
      id,
      author: z.string().trim().min(1).max(100),
      text: z.string().trim().min(1).max(10000),
    }),
    annotations: { readOnlyHint: false },
  },
  ({ id, author, text }) => result(() => store.addComment(id, author, text))
)

server.registerResource(
  'catalog',
  'confuzilla://catalog',
  {
    title: 'Confuzilla: katalog',
    description: 'Lista identyfikatorów i powiązań przykładowych zadań oraz dokumentów.',
    mimeType: 'application/json',
  },
  async (uri) => ({
    contents: [
      {
        uri: uri.href,
        mimeType: 'application/json',
        text: JSON.stringify(store.catalog(), null, 2),
      },
    ],
  })
)

// stdout is reserved for MCP; diagnostics go to stderr.
await server.connect(new StdioServerTransport())
