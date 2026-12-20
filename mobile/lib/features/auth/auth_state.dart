import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/l10n/app_strings.dart';
import '../../core/network/api_client.dart';

enum SessionMode { unauthenticated, liveApi, offlineDemo }

class AuthState {
  final SessionMode mode;
  final bool loading;
  final String? error;
  final String displayName;
  final String? email;
  final String? paperPortfolioId;
  final bool coachingConsent;

  const AuthState({
    this.mode = SessionMode.unauthenticated,
    this.loading = false,
    this.error,
    this.displayName = 'Ali',
    this.email,
    this.paperPortfolioId,
    this.coachingConsent = true,
  });

  bool get isAuthenticated => mode != SessionMode.unauthenticated;
  bool get isLiveApi => mode == SessionMode.liveApi;

  AuthState copyWith({
    SessionMode? mode,
    bool? loading,
    String? error,
    bool clearError = false,
    String? displayName,
    String? email,
    String? paperPortfolioId,
    bool? coachingConsent,
  }) {
    return AuthState(
      mode: mode ?? this.mode,
      loading: loading ?? this.loading,
      error: clearError ? null : (error ?? this.error),
      displayName: displayName ?? this.displayName,
      email: email ?? this.email,
      paperPortfolioId: paperPortfolioId ?? this.paperPortfolioId,
      coachingConsent: coachingConsent ?? this.coachingConsent,
    );
  }
}

class AuthNotifier extends StateNotifier<AuthState> {
  final Ref _ref;

  AuthNotifier(this._ref) : super(const AuthState());

  StockDostApiClient get _api => _ref.read(apiClientProvider);

  Future<bool> signIn({required String email, required String password}) async {
    state = state.copyWith(loading: true, clearError: true);
    try {
      await _api.login(email: email.trim(), password: password);
      await _hydrateSession();
      return true;
    } catch (e) {
      state = state.copyWith(loading: false, error: e.toString());
      return false;
    }
  }

  Future<bool> signUp({
    required String email,
    required String password,
    required String displayName,
  }) async {
    state = state.copyWith(loading: true, clearError: true);
    try {
      await _api.register(
        email: email.trim(),
        password: password,
        displayName: displayName.trim().isEmpty ? 'Investor' : displayName.trim(),
      );
      // Enable personalized coaching opt-in by default during onboarding if desired
      await _api.updateProfile({'coaching_consent': true, 'alerts_consent': true});
      await _hydrateSession();
      return true;
    } catch (e) {
      state = state.copyWith(loading: false, error: e.toString());
      return false;
    }
  }

  Future<void> _hydrateSession() async {
    final profile = await _api.getProfile();
    final portfolios = await _api.listPortfolios();

    String paperId;
    final existingPaper = portfolios.where((p) => p['mode'] == 'paper').toList();
    if (existingPaper.isNotEmpty) {
      paperId = existingPaper.first['id'] as String;
    } else {
      final created = await _api.createPortfolio(
        name: 'Virtual Portfolio',
        mode: 'paper',
        startingCash: '100000.0000',
      );
      paperId = created['id'] as String;
    }

    final localeCode = (profile['locale'] as String?) ?? 'en';
    _ref.read(localeProvider.notifier).state = Locale(localeCode == 'ur' ? 'ur' : 'en');

    state = AuthState(
      mode: SessionMode.liveApi,
      loading: false,
      displayName: (profile['display_name'] as String?) ?? 'Investor',
      email: profile['email'] as String?,
      paperPortfolioId: paperId,
      coachingConsent: (profile['coaching_consent'] as bool?) ?? false,
    );
  }

  void enterOfflineDemo() {
    state = const AuthState(
      mode: SessionMode.offlineDemo,
      loading: false,
      displayName: 'Ali',
      email: 'demo@stockdost.pk',
      coachingConsent: true,
    );
  }

  Future<void> setCoachingConsent(bool enabled) async {
    state = state.copyWith(coachingConsent: enabled);
    if (state.isLiveApi) {
      try {
        await _api.updateProfile({'coaching_consent': enabled});
      } catch (_) {}
    }
  }

  Future<void> signOut() async {
    if (state.isLiveApi) {
      await _api.logout();
    }
    state = const AuthState(mode: SessionMode.unauthenticated);
  }
}

final authProvider = StateNotifierProvider<AuthNotifier, AuthState>(
  (ref) => AuthNotifier(ref),
);
