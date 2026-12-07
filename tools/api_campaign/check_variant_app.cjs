// Exercise the UI with Drive's AngularJS, using the same messages as the GE extension.
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require(require.resolve('playwright', {
  paths: [path.resolve(__dirname, '../../website')],
}))

async function main(game) {
  if (!game) throw new Error('Supply the BeamNG.drive installation directory.')
  const app = path.resolve(__dirname, '../../beamng.cad/FramePipeline/game_ui/ui/modules/apps/CadVariant/app.js')
  const browser = await chromium.launch()
  try {
    const page = await browser.newPage()
    await page.setContent('<main><cad-variant></cad-variant><cad-scene></cad-scene></main>')
    await page.addScriptTag({path: path.join(game, 'ui/lib/ext/angular/angular.js')})
    await page.evaluate(() => {
      angular.module('beamng.apps', [])
      window.commands = []
      window.bngApi = {engineLua: command => window.commands.push(command), serializeToLua: plan => {
        window.scenePlan = plan
        return '{}'
      }}
    })
    await page.addScriptTag({path: app})
    await page.addScriptTag({path: path.resolve(path.dirname(app), '../CadScene/app.js')})
    await page.evaluate(() => angular.bootstrap(document.body, ['beamng.apps']) && true)
    const preview = page.getByRole('button', {name: 'Try ratio'})
    assert.equal(await preview.isDisabled(), true)
    async function observe(state) {
      await page.evaluate(data => {
        angular.element(document.body).injector().get('$rootScope').$broadcast('CadVariantState', data)
      }, state)
    }
    const loaded = {revision:'a'.repeat(64), deviceId:'rearReduction', effectiveRatio:7}
    await observe({loaded})
    await page.getByText('rearReduction', {exact:false}).waitFor()
    await page.locator('cad-variant').getByRole('spinbutton').fill('8')
    await preview.click()
    await page.getByRole('button', {name:'Save variant'}).click()
    await observe({loaded, built:{revision:'b'.repeat(64)}})
    await page.getByRole('button', {name:'Load child'}).click()
    const commands = await page.evaluate(() => window.commands)
    assert.deepEqual(commands.map(command => command.split('extensions.cadVariant.')[1]),
      ['inspect()', 'tune(8)', 'save()', 'activate()'])
    await observe({loaded:{...loaded, effectiveRatio:8}, message:'Child revision confirmed by the spawned vehicle.'})
    await page.getByText('Child revision confirmed by the spawned vehicle.').waitFor()
    assert.equal(await page.getByRole('button', {name:'Load child'}).count(), 0)
    console.log('AngularJS app bound all four commands and displayed the child acknowledgement.')
    const scene = page.locator('cad-scene')
    assert.equal(await scene.getByRole('button', {name:'Run scene'}).isDisabled(), true)
    await scene.getByRole('button', {name:'Add current vehicle'}).click()
    await observe({loaded:{...loaded,model:'fixture'}})
    await scene.getByText('fixture', {exact:false}).waitFor()
    await scene.getByRole('button', {name:'Add box'}).click()
    await scene.getByRole('button', {name:'Run scene'}).click()
    const submitted = await page.evaluate(() => ({plan:window.scenePlan, command:window.commands.at(-1)}))
    assert.match(submitted.command, /cadScene\.setup\(/)
    assert.deepEqual(submitted.plan.vehicles, [{model:'fixture',revision:loaded.revision,position:[0,0,1]}])
    assert.deepEqual(submitted.plan.primitives, [{kind:'box',position:[0,0,1],size:[2,2,1]}])
    console.log('Scene controls submitted the selected revision, map, position and box.')
  } finally {
    await browser.close()
  }
}

main(process.argv[2]).catch(error => { console.error(error); process.exitCode = 1 })
