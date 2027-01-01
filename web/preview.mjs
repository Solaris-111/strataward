import fs from 'node:fs'
const read = (file) => fs.readFileSync('dist-trial/' + file, 'utf8')
let entry = ''
const html = read('index.html')
  .replace(/<script[^>]*src="\/([^"]+)"[^>]*><\/script>/, (_, path) => {
    entry = read(path).replace(/<\/script/gi, '<\\/script')
    return ''
  })
  .replace(/<link[^>]*href="\/([^"]+\.css)"[^>]*>/, (_, path) => '<style>' + read(path) + '</style>')
  .replace('</body>', () => '<script type="module">window.__portable=true;\n' + entry + '</script></body>')
if (
  !entry ||
  !html.includes('id="loading-art"') ||
  html.includes('src="/assets/') ||
  html.includes('href="/assets/') ||
  html.length < 1200000
)
  throw Error('缺少本地资源')
fs.writeFileSync('dist-trial/StrataWard.html', html)
