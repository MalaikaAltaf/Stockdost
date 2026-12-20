import 'dart:math';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Resolves default StockDost FastAPI base URL for Android emulator, Web, and Desktop.
/// Override anytime with `--dart-define=API_BASE_URL=http://YOUR_IP:8000/api/v1`.
String resolveDefaultApiBaseUrl() {
  const envUrl = String.fromEnvironment('API_BASE_URL', defaultValue: '');
  if (envUrl.isNotEmpty) return envUrl;
  if (kIsWeb) return 'http://localhost:8000/api/v1';
  if (defaultTargetPlatform == TargetPlatform.android) {
    return 'http://10.0.2.2:8000/api/v1';
  }
  return 'http://localhost:8000/api/v1';
}

class ApiException implements Exception {
  final int? statusCode;
  final String code;
  final String message;

  const ApiException({this.statusCode, required this.code, required this.message});

  @override
  String toString() => message;
}

class StockDostApiClient {
  final Dio _dio;
  String? _accessToken;
  String? _refreshToken;

  StockDostApiClient({String? baseUrl})
      : _dio = Dio(
          BaseOptions(
            baseUrl: baseUrl ?? resolveDefaultApiBaseUrl(),
            connectTimeout: const Duration(seconds: 10),
            receiveTimeout: const Duration(seconds: 20),
            headers: {'Content-Type': 'application/json'},
          ),
        ) {
    _dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) {
          if (_accessToken != null && _accessToken!.isNotEmpty) {
            options.headers['Authorization'] = 'Bearer $_accessToken';
          }
          handler.next(options);
        },
        onError: (err, handler) async {
          if (err.response?.statusCode == 401 &&
              _refreshToken != null &&
              !err.requestOptions.path.contains('/auth/')) {
            final refreshed = await _tryRefresh();
            if (refreshed) {
              final opts = err.requestOptions;
              opts.headers['Authorization'] = 'Bearer $_accessToken';
              try {
                final retryResp = await _dio.fetch(opts);
                return handler.resolve(retryResp);
              } catch (_) {}
            }
          }
          handler.next(err);
        },
      ),
    );
  }

  String get baseUrl => _dio.options.baseUrl;
  bool get hasTokens => _accessToken != null && _accessToken!.isNotEmpty;

  void setTokens({required String accessToken, required String refreshToken}) {
    _accessToken = accessToken;
    _refreshToken = refreshToken;
  }

  void clearTokens() {
    _accessToken = null;
    _refreshToken = null;
  }

  String _newIdempotencyKey(String prefix) {
    final rand = Random.secure().nextInt(1 << 30);
    return '$prefix-${DateTime.now().microsecondsSinceEpoch}-$rand';
  }

  Future<bool> _tryRefresh() async {
    if (_refreshToken == null) return false;
    try {
      final resp = await _dio.post(
        '/auth/refresh',
        data: {'refresh_token': _refreshToken},
      );
      final data = resp.data as Map<String, dynamic>;
      _accessToken = data['access_token'] as String;
      _refreshToken = data['refresh_token'] as String;
      return true;
    } catch (_) {
      clearTokens();
      return false;
    }
  }

  ApiException _mapError(Object err) {
    if (err is DioException) {
      final data = err.response?.data;
      if (data is Map<String, dynamic>) {
        return ApiException(
          statusCode: err.response?.statusCode,
          code: (data['code'] ?? 'api_error').toString(),
          message: (data['message'] ?? err.message ?? 'Request failed').toString(),
        );
      }
      return ApiException(
        statusCode: err.response?.statusCode,
        code: 'network_error',
        message: 'Could not reach StockDost API at $baseUrl. Ensure FastAPI is running.',
      );
    }
    return ApiException(code: 'unexpected_error', message: err.toString());
  }

  // --- Auth & Profile ---
  Future<Map<String, dynamic>> register({
    required String email,
    required String password,
    required String displayName,
    String locale = 'en',
  }) async {
    try {
      final resp = await _dio.post(
        '/auth/register',
        data: {
          'email': email,
          'password': password,
          'display_name': displayName,
          'locale': locale,
        },
      );
      final data = Map<String, dynamic>.from(resp.data as Map);
      setTokens(
        accessToken: data['access_token'] as String,
        refreshToken: data['refresh_token'] as String,
      );
      return data;
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> login({
    required String email,
    required String password,
  }) async {
    try {
      final resp = await _dio.post(
        '/auth/login',
        data: {'email': email, 'password': password},
      );
      final data = Map<String, dynamic>.from(resp.data as Map);
      setTokens(
        accessToken: data['access_token'] as String,
        refreshToken: data['refresh_token'] as String,
      );
      return data;
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<void> logout() async {
    try {
      if (hasTokens) {
        await _dio.post('/auth/logout', data: {'refresh_token': _refreshToken});
      }
    } catch (_) {
      // Always clear local tokens even on network failure
    } finally {
      clearTokens();
    }
  }

  Future<Map<String, dynamic>> getProfile() async {
    try {
      final resp = await _dio.get('/me/profile');
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> updateProfile(Map<String, dynamic> patch) async {
    try {
      final resp = await _dio.patch('/me/profile', data: patch);
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  // --- Market & News ---
  Future<List<Map<String, dynamic>>> listInstruments({String? sector, String? q}) async {
    try {
      final resp = await _dio.get(
        '/instruments',
        queryParameters: {
          if (sector != null && sector != 'All') 'sector': sector,
          if (q != null && q.isNotEmpty) 'q': q,
        },
      );
      return (resp.data as List).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    } catch (e) {
      throw _mapError(e);
    }
  }

  // --- Portfolios & Trades ---
  Future<List<Map<String, dynamic>>> listPortfolios() async {
    try {
      final resp = await _dio.get('/portfolios');
      return (resp.data as List).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> createPortfolio({
    required String name,
    String mode = 'paper',
    String startingCash = '50000.0000',
  }) async {
    try {
      final resp = await _dio.post(
        '/portfolios',
        data: {'name': name, 'mode': mode, 'starting_cash': startingCash},
      );
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> getPortfolio(String portfolioId) async {
    try {
      final resp = await _dio.get('/portfolios/$portfolioId');
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> submitTrade({
    required String portfolioId,
    required String instrumentId,
    required String side,
    required int quantity,
  }) async {
    try {
      final resp = await _dio.post(
        '/portfolios/$portfolioId/trades',
        data: {
          'instrument_id': instrumentId,
          'side': side,
          'quantity': quantity,
        },
        options: Options(
          headers: {'Idempotency-Key': _newIdempotencyKey('trade')},
        ),
      );
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<List<Map<String, dynamic>>> listTrades(String portfolioId) async {
    try {
      final resp = await _dio.get('/portfolios/$portfolioId/trades');
      return (resp.data as List).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    } catch (e) {
      throw _mapError(e);
    }
  }

  // --- Behavioral ML Review, Decision Journal & AI Coach ---
  Future<Map<String, dynamic>> reviewDecision({
    required String portfolioId,
    required String intent,
    required String reason,
    double proposedSellValue = 0.0,
    String reflection = '',
  }) async {
    try {
      final resp = await _dio.post(
        '/portfolios/$portfolioId/reviews',
        data: {
          'intent': intent,
          'reason': reason,
          'proposed_sell_value': proposedSellValue,
          'reflection': reflection,
        },
      );
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> createDecision({
    required String portfolioId,
    required String intent,
    required String reason,
    String reflection = '',
    String? assessmentId,
  }) async {
    try {
      final resp = await _dio.post(
        '/decisions',
        data: {
          'portfolio_id': portfolioId,
          'assessment_id': assessmentId,
          'intent': intent,
          'reason': reason,
          'reflection': reflection,
        },
      );
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<List<Map<String, dynamic>>> listDecisions() async {
    try {
      final resp = await _dio.get('/decisions');
      return (resp.data as List).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<void> deleteDecision(String decisionId) async {
    try {
      await _dio.delete('/decisions/$decisionId');
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<String> createChatThread({String title = 'Behavioral Coaching Session'}) async {
    try {
      final resp = await _dio.post('/chat/threads', data: {'title': title});
      return (resp.data as Map<String, dynamic>)['id'] as String;
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> sendChatMessage({
    required String threadId,
    required String message,
    String? portfolioId,
    String? locale,
  }) async {
    try {
      final resp = await _dio.post(
        '/chat/threads/$threadId/messages',
        data: {
          'message': message,
          if (portfolioId != null) 'portfolio_id': portfolioId,
          if (locale != null) 'locale': locale,
        },
      );
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  // --- Historical Market Replay ---
  Future<Map<String, dynamic>> startReplay({String startingCash = '50000.0000'}) async {
    try {
      final resp = await _dio.post(
        '/replays',
        data: {'scenario_id': 'psx_crash_rally_v1', 'starting_cash': startingCash},
      );
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> stepReplay(String replayId) async {
    try {
      final resp = await _dio.post('/replays/$replayId/step');
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> replayTrade({
    required String replayId,
    required String side,
    required String symbol,
    required int quantity,
  }) async {
    try {
      final resp = await _dio.post(
        '/replays/$replayId/trades',
        data: {'side': side, 'symbol': symbol, 'quantity': quantity},
      );
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }

  Future<Map<String, dynamic>> resetReplay(String replayId) async {
    try {
      final resp = await _dio.post('/replays/$replayId/reset');
      return Map<String, dynamic>.from(resp.data as Map);
    } catch (e) {
      throw _mapError(e);
    }
  }
}

final apiClientProvider = Provider<StockDostApiClient>((ref) => StockDostApiClient());
