import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:stockdost/main.dart';

Future<void> _enterDemoShell(WidgetTester tester) async {
  await tester.pumpWidget(const ProviderScope(child: StockDostApp()));
  expect(find.text('Sign In to StockDost'), findsOneWidget);
  await tester.ensureVisible(find.byKey(const Key('offline_demo_btn')));
  await tester.tap(find.byKey(const Key('offline_demo_btn')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Auth screen gates app; Home renders Ivory & Teal UI, privacy toggle, and Urdu RTL',
      (WidgetTester tester) async {
    await _enterDemoShell(tester);

    expect(find.text('StockDost'), findsOneWidget);
    expect(find.text('Good morning, Ali'), findsOneWidget);
    expect(find.text('Rs. 104,285'), findsOneWidget);

    await tester.tap(find.byKey(const Key('toggle_balance_visibility')));
    await tester.pumpAndSettle();
    expect(find.text('Rs. ••••••'), findsOneWidget);

    await tester.scrollUntilVisible(find.text('OGDC'), 200);
    expect(find.text('HBL'), findsOneWidget);
    expect(find.text('OGDC'), findsOneWidget);

    await tester.tap(find.byKey(const Key('toggle_locale_button')));
    await tester.pumpAndSettle();
    expect(find.text('مارکیٹ کا خلاصہ'), findsOneWidget);
  });

  testWidgets('Market Explorer filters PSX sectors and executes simulated paper trade into Portfolio',
      (WidgetTester tester) async {
    await _enterDemoShell(tester);

    await tester.tap(find.text('Market'));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('sector_chip_Energy')));
    await tester.pumpAndSettle();
    expect(find.text('HUBC'), findsOneWidget);
    expect(find.text('HBL'), findsNothing);

    await tester.tap(find.byKey(const Key('instrument_tile_HUBC')));
    await tester.pumpAndSettle();
    expect(find.text('HUBC — Trade Ticket'), findsOneWidget);

    await tester.tap(find.byKey(const Key('confirm_paper_trade_btn')));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Portfolio'));
    await tester.pumpAndSettle();
    await tester.drag(find.byKey(const Key('portfolio_list_view')), const Offset(0, -300));
    await tester.pumpAndSettle();
    expect(find.text('HUBC • 10 shares'), findsOneWidget);
  });

  testWidgets('Coach tab supports grounded chat and voluntary decision review journal',
      (WidgetTester tester) async {
    await _enterDemoShell(tester);

    await tester.tap(find.text('Coach'));
    await tester.pumpAndSettle();

    expect(find.text('AI Coach'), findsOneWidget);
    await tester.tap(find.byKey(const Key('coach_chat_input')));
    await tester.pump();
    await tester.enterText(find.byKey(const Key('coach_chat_input')), 'Help me review my HBL dip');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.textContaining('verified virtual portfolio context'), findsOneWidget);

    await tester.tap(find.text('Review Decision'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('save_decision_review_btn')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Saved to Decision Journal'), findsOneWidget);
  });

  testWidgets('Replay tab steps virtual clock without leaking future steps',
      (WidgetTester tester) async {
    await _enterDemoShell(tester);

    await tester.tap(find.text('Replay').last);
    await tester.pumpAndSettle();
    expect(find.text('Day 1 • 01 Mar (Step 1/6)'), findsOneWidget);

    await tester.tap(find.byKey(const Key('replay_buy_btn')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('replay_step_btn')));
    await tester.pumpAndSettle();
    expect(find.text('Day 2 • 02 Mar (Step 2/6)'), findsOneWidget);
  });
}
