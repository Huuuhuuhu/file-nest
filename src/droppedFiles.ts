/** Directory traversal adapted from Quantum v1.5.6 frontend/src/utils/upload.js.
 * Apache-2.0, see licenses/QUANTUM-APACHE-2.0.txt. Keep reading until empty;
 * browsers may return only 100 directory entries in one batch.
 */
export async function droppedFiles(data: DataTransfer) {
  // Capture entries synchronously; the drag data store closes after this event.
  const roots = Array.from(data.items)
    .filter((item) => item.kind === 'file')
    .map((item) => ({
      entry: item.webkitGetAsEntry?.(),
      file: item.getAsFile(),
    }))
  const files: File[] = [],
    directories: string[] = []
  async function walk(entry: FileSystemEntry, parent = ''): Promise<void> {
    if (entry.isFile) {
      const file = await new Promise<File>((resolve, reject) =>
        (entry as FileSystemFileEntry).file(resolve, reject),
      )
      Object.defineProperty(file, 'webkitRelativePath', { value: parent + file.name })
      files.push(file)
      return
    }
    const path = parent + entry.name
    directories.push(path)
    const reader = (entry as FileSystemDirectoryEntry).createReader()
    while (true) {
      const batch = await new Promise<FileSystemEntry[]>((resolve, reject) =>
        reader.readEntries(resolve, reject),
      )
      if (!batch.length) break
      for (const child of batch) await walk(child, path + '/')
    }
  }
  if (roots.length)
    for (const root of roots) {
      if (root.entry) await walk(root.entry)
      else if (root.file) files.push(root.file)
    }
  else files.push(...Array.from(data.files))
  return { files, directories }
}
