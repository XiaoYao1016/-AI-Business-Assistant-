"use strict";

const DEMO_BUSINESS = (() => {
  const DAY = 86400000;
  const LAST_DAY = Date.UTC(2026, 11, 6);
  const number = new Intl.NumberFormat('zh-CN');
  const labels = { store: '门店收银', online: '外卖' };
  const shortDate = (time) => {
    const date = new Date(time);
    return `${date.getUTCMonth() + 1}/${date.getUTCDate()}`;
  };
  const dateInput = (time) => new Date(time).toISOString().slice(0, 10);
  const money = (value) => `¥${number.format(value)}`;
  const sum = (rows, field) => rows.reduce((total, row) => total + row[field], 0);

  const productTotals = [
    ['茉莉奶绿', 1040, 18400], ['青柠乌龙', 935, 15420], ['黑糖珍珠鲜奶', 832, 17300],
    ['桂花乌龙', 718, 10600], ['大红袍奶茶', 659, 12500], ['白桃乌龙', 542, 8730],
    ['芋泥鲜奶', 483, 10050], ['柚香绿茶', 460, 7810], ['抹茶拿铁', 394, 7640],
    ['四季春茶', 365, 5338],
  ];

  // Assign integers while retaining the requested period total.
  function allocate(total, weights) {
    const weightSum = weights.reduce((a, b) => a + b, 0);
    let accumulated = 0;
    let allocated = 0;
    return weights.map((weight) => {
      accumulated += weight;
      const target = Math.round(total * accumulated / weightSum);
      const amount = target - allocated;
      allocated = target;
      return amount;
    });
  }

  function buildPeriod(end, totals) {
    const weights = Array.from({ length: 30 }, (_, index) => {
      const day = end / DAY - 29 + index;
      return 46 + Math.round(8 * Math.sin(day * 1.61) + 6 * Math.cos(day * .8) + (index % 7 === 5 ? 12 : 0));
    });
    const storeOrders = allocate(totals.storeOrders, weights);
    const onlineOrders = allocate(totals.onlineOrders, weights.map((weight, index) => weight * (1 + .14 * Math.sin(index * 1.2))));
    const storeSales = allocate(totals.storeSales, storeOrders.map((orders, index) => orders * (1 + .05 * Math.sin(index))));
    const onlineSales = allocate(totals.onlineSales, onlineOrders.map((orders, index) => orders * (1 + .05 * Math.cos(index))));
    const salesByProduct = allocate(totals.storeSales + totals.onlineSales,
      productTotals.map(([, , sales]) => sales));
    const products = productTotals.map(([name, units], productIndex) => {
      const dailyWeights = weights.map((weight, day) => weight * (1 + .18 * Math.sin(day * .8 + productIndex)));
      return { name, units: allocate(units, dailyWeights), sales: allocate(salesByProduct[productIndex], dailyWeights) };
    });
    return weights.map((_, index) => ({
      date: end - (29 - index) * DAY,
      storeOrders: storeOrders[index],
      onlineOrders: onlineOrders[index],
      storeSales: storeSales[index],
      onlineSales: onlineSales[index],
      products: products.map((product) => ({ name: product.name, units: product.units[index], sales: product.sales[index] })),
    }));
  }

  const days = [
    ...buildPeriod(LAST_DAY - 30 * DAY, { storeOrders: 842, onlineOrders: 465, storeSales: 21395, onlineSales: 12118 }),
    ...buildPeriod(LAST_DAY, { storeOrders: 895, onlineOrders: 496, storeSales: 23388, onlineSales: 13074 }),
  ];
  const displayedRefunds = [
    ['12-03', '17:20', 'store', 18], ['12-03', '15:20', 'online', 16], ['12-03', '13:20', 'online', 22],
    ['12-02', '17:20', 'online', 16], ['12-01', '17:20', 'store', 22], ['12-01', '15:20', 'online', 20],
    ['11-30', '17:20', 'online', 20], ['11-30', '15:20', 'online', 24], ['11-30', '13:20', 'online', 19],
    ['11-28', '17:20', 'online', 19], ['11-27', '17:20', 'store', 23], ['11-27', '15:20', 'online', 25],
    ['11-26', '17:20', 'online', 25], ['11-26', '15:20', 'online', 17], ['11-26', '13:20', 'online', 15],
    ['11-24', '17:20', 'online', 15], ['11-23', '17:20', 'store', 18], ['11-23', '15:20', 'online', 16],
    ['11-22', '17:20', 'online', 16], ['11-22', '15:20', 'online', 22], ['11-22', '13:20', 'online', 20],
  ];
  const sampleAmounts = allocate(1113 - displayedRefunds.reduce((total, entry) => total + entry[3], 0),
    Array.from({ length: 46 }, (_, index) => 15 + (index * 13) % 11));
  const refunds = displayedRefunds.map(([date, time, channel, amount]) => ({
    date: Date.parse(`2026-${date}T00:00:00Z`), time, channel, amount,
  }));
  sampleAmounts.forEach((amount, index) => {
    refunds.push({
      date: LAST_DAY - (1 + Math.floor(index * 29 / 46)) * DAY,
      time: index % 2 ? '13:20' : '17:20',
      channel: index < 10 ? 'online' : 'store',
      amount,
    });
  });
  refunds.sort((a, b) => b.date - a.date || b.time.localeCompare(a.time));
  refunds.forEach((refund, index) => { refund.order = 'DEMO-' + dateInput(refund.date).replaceAll('-', '') + '-' + String(index + 1).padStart(3, '0'); });

  const secondStoreDays = days.map((row, index) => {
    const scale = .73 + .09 * Math.sin(index * .64);
    return {
      date: row.date,
      storeOrders: Math.round(row.storeOrders * scale),
      onlineOrders: Math.round(row.onlineOrders * scale),
      storeSales: Math.round(row.storeSales * scale),
      onlineSales: Math.round(row.onlineSales * scale),
      products: row.products.map(({ name, units, sales }) => ({
        name, units: Math.round(units * scale), sales: Math.round(sales * scale),
      })),
    };
  });
  const secondStoreRefunds = refunds.filter((_, index) => index % 3 !== 0);
  function totals(rows) {
    return {
      sales: sum(rows, 'storeSales') + sum(rows, 'onlineSales'),
      orders: sum(rows, 'storeOrders') + sum(rows, 'onlineOrders'),
    };
  }

  return { DAY, LAST_DAY, number, labels, shortDate, dateInput, money, sum, productTotals, allocate, days, refunds, secondStoreDays, secondStoreRefunds, totals };
})();
