#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Экономика перепродажи квартир с торгов. Все допущения — в константах ниже.
Запуск: python flip_model.py [--mc 1000]"""
import argparse
import random
import statistics

DEPOSIT_RATE = 0.13         # вклады топ-банков
HURDLE_RATE = 0.20          # депозит + премия за риск и труд
SECURED_LOAN_RATE = 0.20    # кредит под залог
USN = 0.15                  # ИП УСН доходы-расходы
MIN_TAX_ON_REVENUE = 0.01
SALE_HAIRCUT = 0.96         # торг на вторичке ~3-4%
OPS_PER_MONTH = 7_000       # ЖКХ + капремонт + налог на имущество
AGENT_EXIT = 0.02           # риелтор на продаже; 0 при самопродаже
REPAIR = 390_000            # 47,2 м2 x 8,3 тыс/м2


def deal(purchase, discount, months, repair=REPAIR, legal=100_000,
         misc=35_000, reserve=0, agent=AGENT_EXIT, usn=USN):
    """discount — скидка к рыночной цене готового аналога (ARV)."""
    market = purchase / (1 - discount)
    sale = market * SALE_HAIRCUT
    costs = repair + legal + misc + reserve + agent * sale + OPS_PER_MONTH * months
    pre_tax = sale - purchase - costs
    tax = max(usn * pre_tax, MIN_TAX_ON_REVENUE * sale) if pre_tax > 0 else 0.0
    net = pre_tax - tax
    roi = net / purchase
    return dict(market=market, sale=sale, costs=costs, gross=sale - purchase,
                pre_tax=pre_tax, tax=tax, net=net, roi=roi, months=months,
                annual=(1 + roi) ** (12 / months) - 1 if roi > -1 else -1)


def breakeven_discount(months, purchase=3_000_000, target=0.0, **kw):
    lo, hi = 0.0, 0.85
    for _ in range(80):
        mid = (lo + hi) / 2
        if deal(purchase, mid, months, **kw)['net'] < target:
            lo = mid
        else:
            hi = mid
    return hi


def levered(purchase, discount, months, ltv=0.60, rate=SECURED_LOAN_RATE, **kw):
    base = deal(purchase, discount, months, **kw)
    debt = purchase * ltv
    interest = debt * rate * months / 12
    equity = purchase - debt
    net = base['net'] - interest
    return dict(base=base, debt=debt, interest=interest, equity=equity, net=net,
                annual=((1 + net / equity) ** (12 / months) - 1) if equity > 0 else -1)


def monte_carlo(threshold, years=5, cash0=3_000_000, contrib=50_000,
                purchase=2_600_000, disc_mu=0.29, disc_sd=0.09,
                reserve=400_000, seed=None):
    """Лот каждые ~3 мес со случайным дисконтом; берём если дисконт >= порога."""
    rng = random.Random(seed)
    cash, running, next_lot = cash0, [], 1.0
    for m in range(1, years * 12 + 1):
        cash += contrib + cash * DEPOSIT_RATE / 12
        for d in list(running):
            if d[0] == m:
                cash += d[1]
                running.remove(d)
        if m >= next_lot and not running and cash >= purchase + reserve:
            disc = min(0.55, max(0.05, rng.gauss(disc_mu, disc_sd)))
            mo = int(max(4, min(24, rng.gauss(10, 4))))
            if disc >= threshold:
                net = deal(purchase, disc, mo, repair=360_000, legal=120_000)['net']
                cash -= purchase
                running.append((m + mo, purchase + net))
                next_lot = m + rng.uniform(1, 4)
            else:
                next_lot = m + rng.uniform(1, 3)
    return cash + sum(x[1] for x in running)


def report(mc=500):
    print('1. ЧУВСТВИТЕЛЬНОСТЬ К ДИСКОНТУ (цикл 10 мес)')
    for d in (0.20, 0.25, 0.30, 0.35, 0.367):
        r = deal(3_023_280, d, 10)
        print(f'  {d*100:5.1f}% | рынок {r["market"]/1e6:5.2f} | продажа {r["sale"]/1e6:5.2f} '
              f'| чистыми {r["net"]/1e3:+7.0f} тыс | {r["annual"]*100:+5.1f}% год.')
    print(f'  безубыточность: {breakeven_discount(10)*100:.1f}%')
    for m in (3, 5, 10, 15):
        need = 3_023_280 * HURDLE_RATE * m / 12
        print(f'  цикл {m:2d} мес -> для hurdle {HURDLE_RATE*100:.0f}% нужен '
              f'{breakeven_discount(m, target=need, purchase=3_023_280)*100:4.1f}%')

    print('\n2. ПЛЕЧО (60%, 20% годовых)')
    for d in (0.25, 0.30, 0.367):
        b, l = deal(3_023_280, d, 10), levered(3_023_280, d, 10)
        print(f'  дисконт {d*100:4.1f}% | без плеча {b["net"]/1e3:+6.0f} тыс ({b["annual"]*100:+4.1f}%) '
              f'| с плечом {l["net"]/1e3:+6.0f} тыс ({l["annual"]*100:+4.1f}%)')

    print(f'\n3. МОНТЕ-КАРЛО: порог отбора ({mc} итераций)')
    invested = 3_000_000 + 600_000 * 5
    for th in (0.15, 0.25, 0.30, 0.35, 0.99):
        res = sorted(monte_carlo(th, seed=i) for i in range(mc))
        label = 'депозит' if th > 0.9 else f'порог {th*100:.0f}%'
        print(f'  {label:12s} медиана {(statistics.median(res)-invested)/1e6:+5.2f} млн | '
              f'худшие 10% {(res[int(mc*0.1)]-invested)/1e6:+5.2f} | лучшие 10% {(res[int(mc*0.9)]-invested)/1e6:+5.2f}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--mc', type=int, default=500)
    report(ap.parse_args().mc)
