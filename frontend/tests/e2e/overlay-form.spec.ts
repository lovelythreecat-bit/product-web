import { expect, test } from '@playwright/test'

test('parent form: built-in mouse and keyboard close never submits; explicit action does', async ({ page }, info) => {
  await page.goto('/tests/fixtures/overlays.html')
  const cases: {variant:string; purpose:string; location:string; activation:string; submits:number; open:string|null}[] = []
  for (const variant of ['dialog', 'drawer']) {
    await page.getByLabel('打开方式').selectOption(variant)
    for (const purpose of ['read', 'edit', 'charge', 'delete']) {
      await page.getByLabel('操作类型').selectOption(purpose)
      for (const location of ['header', 'footer']) {
        for (const activation of ['click', 'Enter', 'Space']) {
          await page.getByRole('button', {name:'查看提交内容'}).click()
          const dialog = page.getByRole('dialog', {name:'核对提交内容'})
          await expect(dialog).toBeVisible()
          await page.keyboard.press('Escape')
          await expect(dialog).toBeVisible()
          if (variant === 'dialog') {
            await page.locator('.el-overlay-dialog[aria-label="核对提交内容"]').click({ position: { x: 2, y: 2 } })
            await expect(dialog).toBeVisible()
          }
          const button = location === 'header' ? dialog.locator('.overlay-header button') : dialog.locator('.overlay-actions').getByRole('button', {name:purpose === 'read' ? '关闭' : '取消', exact:true})
          if (activation === 'click') await button.click()
          else { await button.focus(); await button.press(activation) }
          await expect(dialog, `${variant}/${purpose}/${location}/${activation}`).not.toBeVisible()
          cases.push({variant, purpose, location, activation, submits:Number(await page.getByTestId('form-submits').textContent()), open:await page.getByTestId('form-open').textContent()})
        }
      }
    }
  }
  await info.attach('parent-form-cases', {body:JSON.stringify(cases,null,2),contentType:'application/json'})
  expect.soft(cases.filter(item => item.submits !== 0 || item.open !== 'false')).toEqual([])
  const beforeSubmit = Number(await page.getByTestId('form-submits').textContent())
  await page.getByRole('button', {name:'查看提交内容'}).click()
  await page.getByRole('button', {name:'确认提交'}).click()
  await expect(page.getByTestId('form-submits')).toHaveText(String(beforeSubmit + 1))
  await expect(page.getByRole('dialog', {name:'核对提交内容'})).toBeVisible()
})
