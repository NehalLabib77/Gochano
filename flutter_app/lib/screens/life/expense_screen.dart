import 'package:flutter/material.dart';

import '../../core/language.dart';
import '../../core/theme.dart';
import '../../models/financial_transaction.dart';
import '../../services/financial_service.dart';
import '../../services/monthly_money_service.dart';
import 'grocery_bazar_screen.dart';
import 'daily_expenses_screen.dart';
import 'expense_tracker_screen.dart';
import '../study/monthly_money_screen.dart';

/// The single user-facing money module in Gochano.
///
/// Existing data flows are intentionally reused:
/// - normal daily entries -> `daily_expenses` + central `financial_transactions`
/// - grocery/bazar items -> `bazar_items` + central `financial_transactions`
/// - medicine / commute costs -> central `financial_transactions`
///
/// This screen consolidates those experiences without rewriting the working
/// ledger or Firestore contracts.
class ExpenseScreen extends StatelessWidget {
  const ExpenseScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<bool>(
      valueListenable: EkLanguage.bangla,
      builder: (context, _, _) => Scaffold(
        appBar: AppBar(
          title: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(EkLanguage.text('Expense', 'খরচ')),
              Text(
                EkLanguage.text(
                  'Daily spending, grocery, budget and analytics',
                  'দৈনিক খরচ, বাজার, বাজেট ও বিশ্লেষণ',
                ),
                style: const TextStyle(fontSize: 11, color: EkColors.muted),
              ),
            ],
          ),
          actions: const [
            Padding(
              padding: EdgeInsets.only(right: 12),
              child: LanguageToggle(),
            ),
          ],
        ),
        body: StreamBuilder<List<FinancialTransactionModel>>(
          stream: FinancialService.monthStream(DateTime.now()),
          builder: (context, snap) {
            final items = snap.data ?? const <FinancialTransactionModel>[];
            final summary = FinancialService.summary(items);
            final bySource = summary.bySource;

            return ListView(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 100),
              children: [
                _overviewCard(context, summary),
                const SizedBox(height: 14),
                _quickActions(context),
                const SizedBox(height: 14),
                _breakdownCard(context, bySource),
              ],
            );
          },
        ),
      ),
    );
  }

  Widget _overviewCard(BuildContext context, FinancialSummary summary) {
    return FutureBuilder<double>(
      future: MonthlyMoneyService.getBudget(DateTime.now()),
      builder: (context, budgetSnap) {
        final budget = budgetSnap.data ?? 0;
        final remaining = budget - summary.totalSpending;
        final hasBudget = budget > 0;
        final progress = hasBudget
            ? (summary.totalSpending / budget).clamp(0.0, 1.0).toDouble()
            : 0.0;

        return Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            gradient: Theme.of(context).brightness == Brightness.dark
                ? const LinearGradient(
                    colors: [Color(0xFF1E293B), Color(0xFF172033)],
                  )
                : const LinearGradient(
                    colors: [Color(0xFFF4FCEB), Color(0xFFFFF8E8)],
                  ),
            borderRadius: BorderRadius.circular(24),
            border: Border.all(
              color: Theme.of(context).brightness == Brightness.dark
                  ? const Color(0xFF334155)
                  : const Color(0xFFE0EACD),
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    width: 44,
                    height: 44,
                    decoration: BoxDecoration(
                      color: const Color(0xFFE9F8EB),
                      borderRadius: BorderRadius.circular(14),
                    ),
                    child: const Icon(
                      Icons.account_balance_wallet_rounded,
                      color: EkColors.green,
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          EkLanguage.text('This month', 'এই মাস'),
                          style: const TextStyle(
                            color: EkColors.muted,
                            fontSize: 12,
                          ),
                        ),
                        Text(
                          '৳${summary.totalSpending.toStringAsFixed(0)}',
                          style: const TextStyle(
                            fontSize: 28,
                            fontWeight: FontWeight.w900,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 18),
              if (hasBudget) ...[
                Row(
                  children: [
                    Expanded(
                      child: _miniStat(
                        EkLanguage.text('Budget', 'বাজেট'),
                        '৳${budget.toStringAsFixed(0)}',
                      ),
                    ),
                    Expanded(
                      child: _miniStat(
                        EkLanguage.text('Remaining', 'বাকি'),
                        '৳${remaining.toStringAsFixed(0)}',
                        valueColor: remaining < 0 ? EkColors.red : EkColors.green,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                ClipRRect(
                  borderRadius: BorderRadius.circular(999),
                  child: LinearProgressIndicator(
                    value: progress,
                    minHeight: 8,
                    backgroundColor: Colors.black.withValues(alpha: .06),
                  ),
                ),
              ] else
                Text(
                  EkLanguage.text(
                    'Set a monthly budget to track how much remains.',
                    'কত টাকা বাকি আছে দেখতে মাসিক বাজেট সেট করুন।',
                  ),
                  style: const TextStyle(color: EkColors.muted, fontSize: 12),
                ),
            ],
          ),
        );
      },
    );
  }

  Widget _miniStat(String label, String value, {Color? valueColor}) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: const TextStyle(fontSize: 11, color: EkColors.muted)),
        const SizedBox(height: 2),
        Text(
          value,
          style: TextStyle(
            fontSize: 17,
            fontWeight: FontWeight.w900,
            color: valueColor,
          ),
        ),
      ],
    );
  }

  Widget _quickActions(BuildContext context) {
    final actions = <_ExpenseAction>[
      _ExpenseAction(
        icon: Icons.add_card_rounded,
        title: EkLanguage.text('Daily expense', 'দৈনিক খরচ'),
        subtitle: EkLanguage.text(
          'Breakfast, lunch, snacks, dinner and other',
          'নাশতা, দুপুর, স্ন্যাকস, রাত ও অন্যান্য',
        ),
        tint: const Color(0xFFFFF3D9),
        page: const DailyExpensesScreen(),
      ),
      _ExpenseAction(
        icon: Icons.shopping_basket_rounded,
        title: EkLanguage.text('Grocery / Bazar', 'বাজার'),
        subtitle: EkLanguage.text(
          'List, quantity, unit price and purchased items',
          'তালিকা, পরিমাণ, ইউনিট মূল্য ও কেনা পণ্য',
        ),
        tint: const Color(0xFFEAF7E6),
        page: const GroceryBazarScreen(),
      ),
      _ExpenseAction(
        icon: Icons.calendar_month_rounded,
        title: EkLanguage.text('Calendar & analytics', 'ক্যালেন্ডার ও বিশ্লেষণ'),
        subtitle: EkLanguage.text(
          'History, categories and monthly breakdown',
          'ইতিহাস, ক্যাটাগরি ও মাসিক হিসাব',
        ),
        tint: const Color(0xFFE8F1FF),
        page: const ExpenseTrackerScreen(),
      ),
      _ExpenseAction(
        icon: Icons.savings_rounded,
        title: EkLanguage.text('Budget', 'বাজেট'),
        subtitle: EkLanguage.text(
          'Set your monthly budget and view remaining money',
          'মাসিক বাজেট সেট করুন ও বাকি টাকা দেখুন',
        ),
        tint: const Color(0xFFF3E9FF),
        page: const MonthlyMoneyScreen(),
      ),
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          EkLanguage.text('Manage Expense', 'খরচ পরিচালনা'),
          style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w900),
        ),
        const SizedBox(height: 10),
        GridView.builder(
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          itemCount: actions.length,
          gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: 2,
            mainAxisExtent: 154,
            crossAxisSpacing: 12,
            mainAxisSpacing: 12,
          ),
          itemBuilder: (context, index) {
            final action = actions[index];
            return InkWell(
              borderRadius: BorderRadius.circular(22),
              onTap: () => Navigator.push(
                context,
                MaterialPageRoute(builder: (_) => action.page),
              ),
              child: Container(
                padding: const EdgeInsets.all(15),
                decoration: BoxDecoration(
                  color: action.tint,
                  borderRadius: BorderRadius.circular(22),
                  border: Border.all(color: Colors.black.withValues(alpha: .04)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(action.icon, size: 30),
                    const Spacer(),
                    Text(
                      action.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      action.subtitle,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontSize: 10.5, color: EkColors.muted),
                    ),
                  ],
                ),
              ),
            );
          },
        ),
      ],
    );
  }

  Widget _breakdownCard(BuildContext context, Map<String, double> bySource) {
    final rows = [
      ('daily', EkLanguage.text('Daily', 'দৈনিক'), Icons.restaurant_rounded),
      ('bazar', EkLanguage.text('Grocery / Bazar', 'বাজার'), Icons.shopping_basket_rounded),
      ('medicine', EkLanguage.text('Medicine', 'ওষুধ'), Icons.medication_rounded),
      ('commute', EkLanguage.text('Transport', 'যাতায়াত'), Icons.directions_bus_rounded),
    ];

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              EkLanguage.text('Monthly Breakdown', 'মাসিক খরচের হিসাব'),
              style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w900),
            ),
            const SizedBox(height: 8),
            for (final row in rows) ...[
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Row(
                  children: [
                    Icon(row.$3, size: 20, color: EkColors.muted),
                    const SizedBox(width: 10),
                    Expanded(child: Text(row.$2)),
                    Text(
                      '৳${(bySource[row.$1] ?? 0).toStringAsFixed(0)}',
                      style: const TextStyle(fontWeight: FontWeight.w800),
                    ),
                  ],
                ),
              ),
              if (row != rows.last) const Divider(height: 1),
            ],
          ],
        ),
      ),
    );
  }
}

class _ExpenseAction {
  const _ExpenseAction({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.tint,
    required this.page,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final Color tint;
  final Widget page;
}
