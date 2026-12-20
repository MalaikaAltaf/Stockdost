import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/l10n/app_strings.dart';
import '../../core/network/api_client.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/stockdost_components.dart';
import '../auth/auth_state.dart';

class JournalEntry {
  final String id;
  final String intent;
  final String reason;
  final String reflection;
  final DateTime createdAt;

  const JournalEntry({
    required this.id,
    required this.intent,
    required this.reason,
    required this.reflection,
    required this.createdAt,
  });
}

class CoachChatItem {
  final bool isUser;
  final String text;
  final List<String> evidenceIds;
  final List<String> questions;
  final String? limitation;

  const CoachChatItem({
    required this.isUser,
    required this.text,
    this.evidenceIds = const [],
    this.questions = const [],
    this.limitation,
  });
}

final journalEntriesProvider = StateProvider<List<JournalEntry>>((ref) => [
      JournalEntry(
        id: 'dec-1',
        intent: 'HOLD',
        reason: 'planned_strategy',
        reflection: 'Staying invested in HBL for my 5-year goal despite a 1% dip.',
        createdAt: DateTime(2026, 12, 18, 9, 30),
      ),
    ]);

const Map<String, String> _reasonApiMap = {
  'Market Fear': 'market_fear',
  'Personal Financial Need': 'personal_financial_need',
  'Planned Strategy': 'planned_strategy',
  'Company News': 'company_news',
  'Prefer Not to Say': 'prefer_not_to_say',
};

class CoachScreen extends ConsumerStatefulWidget {
  const CoachScreen({super.key});

  @override
  ConsumerState<CoachScreen> createState() => _CoachScreenState();
}

class _CoachScreenState extends ConsumerState<CoachScreen> {
  final _msgController = TextEditingController();
  String _selectedReason = 'Market Fear';
  String? _liveThreadId;
  bool _sending = false;
  bool _reviewing = false;
  Map<String, dynamic>? _lastReviewResult;

  final List<CoachChatItem> _messages = [
    const CoachChatItem(
      isUser: false,
      text:
          'Welcome to StockDost Behavioral Coach. I help you reflect on observable portfolio factors and verified news — never buy/sell directives.',
      evidenceIds: ['news:psx-news-001', 'portfolio:virtual-main'],
      questions: [
        'Does your current plan match your long-term investment horizon?',
        'Would you like to review a simulated buy, sell, or hold decision?',
      ],
      limitation: 'Educational paper-trading coaching only; not personalized financial advice.',
    ),
  ];

  @override
  void dispose() {
    _msgController.dispose();
    super.dispose();
  }

  Future<void> _sendMessage(bool isUrdu) async {
    final text = _msgController.text.trim();
    if (text.isEmpty || _sending) return;

    final auth = ref.read(authProvider);
    setState(() {
      _sending = true;
      _messages.add(CoachChatItem(isUser: true, text: text));
      _msgController.clear();
    });

    if (auth.isLiveApi) {
      try {
        final api = _refApi;
        _liveThreadId ??= await api.createChatThread();
        final resp = await api.sendChatMessage(
          threadId: _liveThreadId!,
          message: text,
          portfolioId: auth.paperPortfolioId,
          locale: isUrdu ? 'ur' : 'en',
        );
        final structured = resp['structured'] as Map<String, dynamic>?;
        if (mounted) {
          setState(() {
            _messages.add(
              CoachChatItem(
                isUser: false,
                text: (resp['content'] ?? '').toString(),
                evidenceIds: ((resp['evidence_ids'] as List?) ?? []).map((e) => e.toString()).toList(),
                questions: ((structured?['reflection_questions'] as List?) ?? [])
                    .map((e) => e.toString())
                    .toList(),
                limitation: structured?['limitations']?.toString(),
              ),
            );
            _sending = false;
          });
        }
        return;
      } catch (e) {
        if (mounted) {
          setState(() {
            _messages.add(CoachChatItem(isUser: false, text: 'Fallback mode: $e'));
            _sending = false;
          });
        }
        return;
      }
    }

    // Offline Demo Mode
    setState(() {
      _messages.add(
        CoachChatItem(
          isUser: false,
          text: isUrdu
              ? 'آپ کے ورچوئل پورٹ فولیو کے حقائق اور حالیہ مصدقہ خبروں کے مطابق یہ ایک پرسکون تعلیمی جائزہ ہے۔ حتمی فیصلہ آپ کا ہے۔'
              : 'Based on your verified virtual portfolio context, take a moment to separate short-term price noise from your long-term goal. You remain in full control.',
          evidenceIds: const ['portfolio:virtual-main', 'news:psx-news-003'],
          questions: isUrdu
              ? const ['کیا یہ اقدام آپ کے 5 سالہ ہدف کے مطابق ہے؟']
              : const ['Is this driven by a personal cash need or short-term volatility?'],
          limitation: isUrdu
              ? 'یہ صرف سمولیشن تعلیمی کوچنگ ہے، کوئی خرید/فروخت کا مشورہ نہیں۔'
              : 'Educational simulation coaching only; no buy/sell advice or guaranteed returns.',
        ),
      );
      _sending = false;
    });
  }

  StockDostApiClient get _refApi => ref.read(apiClientProvider);

  Future<void> _runLiveMlReviewAndSave() async {
    if (_reviewing) return;
    setState(() => _reviewing = true);
    final auth = ref.read(authProvider);
    final apiReason = _reasonApiMap[_selectedReason] ?? 'unknown';

    if (auth.isLiveApi && auth.paperPortfolioId != null) {
      try {
        final review = await _refApi.reviewDecision(
          portfolioId: auth.paperPortfolioId!,
          intent: 'sell',
          reason: apiReason,
          proposedSellValue: 25000.0,
          reflection: 'Voluntary review triggered from mobile app.',
        );
        final saved = await _refApi.createDecision(
          portfolioId: auth.paperPortfolioId!,
          assessmentId: review['assessment_id'] as String?,
          intent: 'sell',
          reason: apiReason,
          reflection: 'Reviewed with ML behavioral engine.',
        );
        final entries = ref.read(journalEntriesProvider);
        ref.read(journalEntriesProvider.notifier).state = [
          JournalEntry(
            id: saved['id'] as String,
            intent: (saved['intent'] as String).toUpperCase(),
            reason: saved['reason'] as String,
            reflection: (saved['reflection'] as String?) ?? '',
            createdAt: DateTime.now(),
          ),
          ...entries,
        ];
        if (mounted) {
          setState(() {
            _lastReviewResult = review;
            _reviewing = false;
          });
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('ML Review completed & saved to Decision Journal'),
              backgroundColor: AppColors.teal,
            ),
          );
        }
        return;
      } catch (e) {
        if (mounted) {
          setState(() => _reviewing = false);
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Review error: $e')));
        }
        return;
      }
    }

    // Offline Demo Mode
    final entries = ref.read(journalEntriesProvider);
    final newEntry = JournalEntry(
      id: 'dec-${entries.length + 1}',
      intent: 'REVIEW',
      reason: _selectedReason,
      reflection: 'Voluntary decision review completed via StockDost Coach.',
      createdAt: DateTime.now(),
    );
    ref.read(journalEntriesProvider.notifier).state = [newEntry, ...entries];
    setState(() => _reviewing = false);
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Saved to Decision Journal (editable & deletable anytime)'),
          backgroundColor: AppColors.teal,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final isUrdu = ref.watch(localeProvider).languageCode == 'ur';
    final auth = ref.watch(authProvider);
    final journal = ref.watch(journalEntriesProvider);

    final assessment = _lastReviewResult?['assessment'] as Map<String, dynamic>?;
    final topFactors = (assessment?['top_factors'] as List?) ?? [];

    return DefaultTabController(
      length: 3,
      child: Column(
        children: [
          const TabBar(
            labelColor: AppColors.teal,
            indicatorColor: AppColors.teal,
            tabs: [
              Tab(text: 'AI Coach'),
              Tab(text: 'Review Decision'),
              Tab(text: 'Journal'),
            ],
          ),
          Expanded(
            child: TabBarView(
              children: [
                // Tab 1: Grounded Bilingual AI Coach Chat
                Column(
                  children: [
                    Expanded(
                      child: ListView.builder(
                        primary: false,
                        reverse: true,
                        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
                        padding: const EdgeInsets.all(AppSpacing.md),
                        itemCount: _messages.length,
                        itemBuilder: (_, i) {
                          final m = _messages[_messages.length - 1 - i];
                          return Align(
                            alignment: m.isUser
                                ? AlignmentDirectional.centerEnd
                                : AlignmentDirectional.centerStart,
                            child: Container(
                              margin: const EdgeInsets.only(bottom: AppSpacing.sm),
                              padding: const EdgeInsets.all(AppSpacing.md),
                              constraints: const BoxConstraints(maxWidth: 340),
                              decoration: BoxDecoration(
                                color: m.isUser ? AppColors.teal : AppColors.cardSurface,
                                borderRadius: BorderRadius.circular(AppRadius.lg),
                                border: m.isUser ? null : Border.all(color: AppColors.borderSubtle),
                              ),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    m.text,
                                    style: AppTypography.bodySmall.copyWith(
                                      color: m.isUser ? Colors.white : AppColors.textPrimary,
                                    ),
                                  ),
                                  if (m.evidenceIds.isNotEmpty) ...[
                                    const SizedBox(height: AppSpacing.xs),
                                    Wrap(
                                      spacing: 6,
                                      runSpacing: 4,
                                      children: m.evidenceIds
                                          .map((e) => StatusBadge(label: e, type: StatusBadgeType.virtual))
                                          .toList(),
                                    ),
                                  ],
                                  if (m.questions.isNotEmpty) ...[
                                    const SizedBox(height: AppSpacing.xs),
                                    ...m.questions.map(
                                      (q) => Padding(
                                        padding: const EdgeInsets.only(top: 2),
                                        child: Text('• $q', style: AppTypography.caption.copyWith(color: AppColors.teal)),
                                      ),
                                    ),
                                  ],
                                  if (m.limitation != null) ...[
                                    const SizedBox(height: AppSpacing.xs),
                                    Text(m.limitation!, style: AppTypography.caption),
                                  ],
                                ],
                              ),
                            ),
                          );
                        },
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.all(AppSpacing.sm),
                      child: Row(
                        children: [
                          Expanded(
                            child: TextField(
                              key: const Key('coach_chat_input'),
                              controller: _msgController,
                              onSubmitted: (_) => _sendMessage(isUrdu),
                              decoration: InputDecoration(
                                hintText: isUrdu ? 'اپنا سوال لکھیں...' : 'Ask about your portfolio calmly...',
                              ),
                            ),
                          ),
                          const SizedBox(width: AppSpacing.xs),
                          IconButton.filled(
                            key: const Key('coach_chat_send'),
                            style: IconButton.styleFrom(backgroundColor: AppColors.teal),
                            onPressed: _sending ? null : () => _sendMessage(isUrdu),
                            icon: const Icon(Icons.send, color: Colors.white),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),

                // Tab 2: Voluntary Decision Review (Live LightGBM + TreeSHAP)
                ListView(
                  primary: false,
                  physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
                  padding: const EdgeInsets.all(AppSpacing.md),
                  children: [
                    Card(
                      color: AppColors.mistGreen,
                      child: Padding(
                        padding: const EdgeInsets.all(AppSpacing.md),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Voluntary Decision Review', style: AppTypography.h3),
                            const SizedBox(height: 4),
                            Text(
                              'No order lock or forced delay. Select your reason to inspect ML TreeSHAP factors or skip anytime.',
                              style: AppTypography.bodySmall,
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    Wrap(
                      spacing: AppSpacing.xs,
                      runSpacing: AppSpacing.xs,
                      children: _reasonApiMap.keys.map((reason) {
                        final selected = _selectedReason == reason;
                        return ChoiceChip(
                          label: Text(reason),
                          selected: selected,
                          selectedColor: AppColors.teal,
                          labelStyle: AppTypography.caption.copyWith(
                            color: selected ? Colors.white : AppColors.textPrimary,
                          ),
                          onSelected: (_) => setState(() => _selectedReason = reason),
                        );
                      }).toList(),
                    ),
                    const SizedBox(height: AppSpacing.md),
                    FilledButton(
                      key: const Key('save_decision_review_btn'),
                      onPressed: _reviewing ? null : _runLiveMlReviewAndSave,
                      child: Text(_reviewing ? 'Running ML Review...' : 'Save Voluntary Reflection'),
                    ),
                    if (assessment != null) ...[
                      const SizedBox(height: AppSpacing.md),
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(AppSpacing.md),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                'ML Assessment (${assessment['model_version']})',
                                style: AppTypography.h3,
                              ),
                              const SizedBox(height: 4),
                              Text(
                                'Policy: ${assessment['policy']} • Score: ${assessment['score'] ?? 'N/A (Safety Override)'}',
                                style: AppTypography.bodySmall,
                              ),
                              if (topFactors.isNotEmpty) ...[
                                const Divider(height: AppSpacing.md),
                                Text('Top TreeSHAP Observable Factors:', style: AppTypography.caption),
                                ...topFactors.map((raw) {
                                  final f = raw as Map<String, dynamic>;
                                  final lbl = isUrdu ? f['label_ur'] : f['label_en'];
                                  return Padding(
                                    padding: const EdgeInsets.only(top: 4),
                                    child: Text(
                                      '• $lbl (value: ${f['value']}, SHAP: ${f['shap_contribution']})',
                                      style: AppTypography.bodySmall,
                                    ),
                                  );
                                }),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ],
                  ],
                ),

                // Tab 3: Decision Journal & Memory Controls
                ListView(
                  primary: false,
                  physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
                  padding: const EdgeInsets.all(AppSpacing.md),
                  children: [
                    Card(
                      child: SwitchListTile(
                        title: const Text('Personalized Coaching Memory'),
                        subtitle: const Text('Opt out anytime; no historical context used after opt-out'),
                        value: auth.coachingConsent,
                        activeThumbColor: AppColors.teal,
                        onChanged: (v) => ref.read(authProvider.notifier).setCoachingConsent(v),
                      ),
                    ),
                    const SizedBox(height: AppSpacing.sm),
                    ...journal.map(
                      (entry) => Card(
                        child: ListTile(
                          title: Text('${entry.intent} • ${entry.reason}'),
                          subtitle: Text(entry.reflection),
                          trailing: IconButton(
                            icon: const Icon(Icons.delete_outline, color: AppColors.error),
                            onPressed: () async {
                              if (auth.isLiveApi) {
                                try {
                                  await _refApi.deleteDecision(entry.id);
                                } catch (_) {}
                              }
                              ref.read(journalEntriesProvider.notifier).state =
                                  journal.where((e) => e.id != entry.id).toList();
                            },
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
