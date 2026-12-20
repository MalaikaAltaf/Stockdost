import 'package:flutter/material.dart';

/// StockDost Design System v1.0 — Ivory & Teal Tokens.
abstract final class AppColors {
  // Primary & Brand
  static const Color teal = Color(0xFF17565A);
  static const Color tealLight = Color(0xFF237075);

  // Neutrals & Surfaces
  static const Color ivory = Color(0xFFF7F3EA);
  static const Color cardSurface = Color(0xFFFFFFFF);
  static const Color mistGreen = Color(0xFFE4EBDD);
  static const Color sand = Color(0xFFD8BA92);
  static const Color borderSubtle = Color(0xFFE5E1D8);

  // Semantic
  static const Color success = Color(0xFF166534);
  static const Color successBg = Color(0xFFE6F4EA);
  static const Color error = Color(0xFFB42318);
  static const Color errorBg = Color(0xFFFCE8E6);
  static const Color warning = Color(0xFFB7791F);
  static const Color warningBg = Color(0xFFFEF3C7);

  // Typography
  static const Color textPrimary = Color(0xFF233A39);
  static const Color textMuted = Color(0xFF606D68);
}

/// 8-pt spacing system matching Design System v1.0.
abstract final class AppSpacing {
  static const double xxs = 4;
  static const double xs = 8;
  static const double sm = 12;
  static const double md = 16;
  static const double lg = 24;
  static const double xl = 32;
  static const double xxl = 40;
}

/// Corner radii tokens.
abstract final class AppRadius {
  static const double xs = 4;
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 24;
}

/// Typography scale (Inter / system fallback, scalable for accessibility).
abstract final class AppTypography {
  static const TextStyle h1 = TextStyle(
    fontSize: 32,
    fontWeight: FontWeight.w600,
    color: AppColors.textPrimary,
    height: 1.2,
  );

  static const TextStyle h2 = TextStyle(
    fontSize: 24,
    fontWeight: FontWeight.w600,
    color: AppColors.textPrimary,
    height: 1.25,
  );

  static const TextStyle h3 = TextStyle(
    fontSize: 20,
    fontWeight: FontWeight.w500,
    color: AppColors.textPrimary,
    height: 1.3,
  );

  static const TextStyle body = TextStyle(
    fontSize: 16,
    fontWeight: FontWeight.w400,
    color: AppColors.textPrimary,
    height: 1.45,
  );

  static const TextStyle bodySmall = TextStyle(
    fontSize: 14,
    fontWeight: FontWeight.w400,
    color: AppColors.textMuted,
    height: 1.4,
  );

  static const TextStyle caption = TextStyle(
    fontSize: 12,
    fontWeight: FontWeight.w500,
    color: AppColors.textMuted,
    height: 1.3,
  );
}
