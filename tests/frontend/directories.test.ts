import { describe, it, expect } from 'vitest'
import { droppedFiles } from '../../src/droppedFiles'

describe('directory uploads', () => {
  it('reads every batch, nested files, empty directories and loose files', async () => {
    const leaf = (name: string) => ({
      name,
      isFile: true,
      file: (resolve: (file: File) => void) => resolve(new File([name], name)),
    })
    const directory = (name: string, batches: any[][]) => ({
      name,
      isFile: false,
      createReader: () => {
        let index = 0
        return {
          readEntries: (resolve: (entries: any[]) => void) => resolve(batches[index++] || []),
        }
      },
    })
    const root = directory('root', [
      Array.from({ length: 100 }, (_, i) => leaf(`${i}.txt`)),
      [directory('nested', [[leaf('more.txt')]]), directory('empty', [])],
    ])
    const result = await droppedFiles({
      items: [
        { kind: 'file', webkitGetAsEntry: () => root, getAsFile: () => null },
        { kind: 'file', getAsFile: () => new File(['loose'], 'loose.txt') },
      ],
      files: [],
    } as unknown as DataTransfer)
    expect(result.files).toHaveLength(102)
    expect(result.files[100].webkitRelativePath).toBe('root/nested/more.txt')
    expect(result.directories).toEqual(['root', 'root/nested', 'root/empty'])
    expect(result.files[101].name).toBe('loose.txt')
  })
  it('propagates directory read failures instead of silently uploading a partial tree', async () => {
    const entry = {
      name: 'unreadable',
      isFile: false,
      createReader: () => ({
        readEntries: (_: unknown, reject: (error: Error) => void) =>
          reject(new Error('Access denied')),
      }),
    }
    await expect(
      droppedFiles({
        items: [{ kind: 'file', webkitGetAsEntry: () => entry, getAsFile: () => null }],
      } as unknown as DataTransfer),
    ).rejects.toThrow('Access denied')
  })
})
