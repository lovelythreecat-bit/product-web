const task=await taskSpace('Feima auth deployment 2026-10-31');
const page=task.page('p1');
console.log({spaceId:task.spaceId});
await page.goto('http://192.0.2.1/login');
await page.waitForSelector('.app-header');
console.log(await page.snapshot());
