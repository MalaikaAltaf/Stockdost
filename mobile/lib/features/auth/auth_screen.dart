import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/stockdost_components.dart';
import '../portfolio/portfolio_state.dart';
import 'auth_state.dart';

class AuthScreen extends ConsumerStatefulWidget {
  const AuthScreen({super.key});

  @override
  ConsumerState<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends ConsumerState<AuthScreen> {
  bool _isSignUp = false;
  final _nameCtrl = TextEditingController(text: 'Ali');
  final _emailCtrl = TextEditingController();
  final _passCtrl = TextEditingController();

  @override
  void dispose() {
    _nameCtrl.dispose();
    _emailCtrl.dispose();
    _passCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final notifier = ref.read(authProvider.notifier);
    final ok = _isSignUp
        ? await notifier.signUp(
            email: _emailCtrl.text,
            password: _passCtrl.text,
            displayName: _nameCtrl.text,
          )
        : await notifier.signIn(
            email: _emailCtrl.text,
            password: _passCtrl.text,
          );
    if (ok && mounted) {
      await ref.read(portfolioProvider.notifier).refreshFromApi();
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authProvider);
    final apiUrl = ref.watch(apiClientProvider).baseUrl;

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(AppSpacing.lg),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      StockDostLogoMark(size: 32),
                      SizedBox(width: AppSpacing.xs),
                      Text(
                        'StockDost',
                        style: TextStyle(
                          fontSize: 28,
                          fontWeight: FontWeight.w700,
                          color: AppColors.teal,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.xs),
                  Text(
                    'A learning-first stock investing app with ML behavioral coaching.',
                    style: AppTypography.bodySmall,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  const Center(
                    child: StatusBadge(
                      label: 'Simulation Mode • Paper PKR Only',
                      type: StatusBadgeType.virtual,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.lg),

                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(AppSpacing.md),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            _isSignUp ? 'Create Investor Account' : 'Sign In to StockDost',
                            style: AppTypography.h3,
                          ),
                          const SizedBox(height: AppSpacing.md),
                          if (_isSignUp) ...[
                            TextField(
                              key: const Key('auth_name_field'),
                              controller: _nameCtrl,
                              decoration: const InputDecoration(
                                labelText: 'Display Name',
                                prefixIcon: Icon(Icons.person_outline),
                              ),
                            ),
                            const SizedBox(height: AppSpacing.sm),
                          ],
                          TextField(
                            key: const Key('auth_email_field'),
                            controller: _emailCtrl,
                            keyboardType: TextInputType.emailAddress,
                            decoration: const InputDecoration(
                              labelText: 'Email Address',
                              prefixIcon: Icon(Icons.email_outlined),
                            ),
                          ),
                          const SizedBox(height: AppSpacing.sm),
                          TextField(
                            key: const Key('auth_password_field'),
                            controller: _passCtrl,
                            obscureText: true,
                            decoration: const InputDecoration(
                              labelText: 'Password (min 8 chars)',
                              prefixIcon: Icon(Icons.lock_outline),
                            ),
                          ),
                          if (auth.error != null) ...[
                            const SizedBox(height: AppSpacing.sm),
                            Text(
                              auth.error!,
                              style: AppTypography.bodySmall.copyWith(color: AppColors.error),
                            ),
                          ],
                          const SizedBox(height: AppSpacing.md),
                          FilledButton(
                            key: const Key('auth_submit_btn'),
                            onPressed: auth.loading ? null : _submit,
                            child: auth.loading
                                ? const SizedBox(
                                    height: 20,
                                    width: 20,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                      color: Colors.white,
                                    ),
                                  )
                                : Text(_isSignUp ? 'Create Account' : 'Sign In'),
                          ),
                          const SizedBox(height: AppSpacing.xs),
                          TextButton(
                            onPressed: () => setState(() => _isSignUp = !_isSignUp),
                            child: Text(
                              _isSignUp
                                  ? 'Already have an account? Sign In'
                                  : 'New to StockDost? Create Account',
                              style: AppTypography.bodySmall.copyWith(
                                color: AppColors.teal,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: AppSpacing.md),
                  OutlinedButton(
                    key: const Key('offline_demo_btn'),
                    onPressed: () => ref.read(authProvider.notifier).enterOfflineDemo(),
                    child: const Text('Continue in Offline Demo Mode'),
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    'API Endpoint: $apiUrl',
                    style: AppTypography.caption,
                    textAlign: TextAlign.center,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
