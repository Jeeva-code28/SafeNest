import 'package:flutter/material.dart';

/// SafeNest color tokens designed for calm clarity and WCAG AA contrast.
class AppColors {
  const AppColors._();

  // Brand & Neutrals (Light)
  static const Color primary = Color(0xFF1E4E8C);
  static const Color primaryContainer = Color(0xFFDCE8F8);
  static const Color backgroundLight = Color(0xFFF6F8FB);
  static const Color surfaceLight = Color(0xFFFFFFFF);
  static const Color surfaceMutedLight = Color(0xFFEDF1F7);
  static const Color borderLight = Color(0xFFD6DEEA);
  static const Color textPrimaryLight = Color(0xFF152238);
  static const Color textSecondaryLight = Color(0xFF4A5B73);

  // Brand & Neutrals (Dark)
  static const Color primaryDark = Color(0xFF7CB2F5);
  static const Color primaryContainerDark = Color(0xFF1A355C);
  static const Color backgroundDark = Color(0xFF0F1622);
  static const Color surfaceDark = Color(0xFF182233);
  static const Color surfaceMutedDark = Color(0xFF212E42);
  static const Color borderDark = Color(0xFF2E3F59);
  static const Color textPrimaryDark = Color(0xFFF1F5FA);
  static const Color textSecondaryDark = Color(0xFFB3C0D4);

  // Semantic Status Colors (never used without accompanying icon + label)
  static const Color safe = Color(0xFF2E7D32);
  static const Color safeBgLight = Color(0xFFE8F5E9);
  static const Color safeBgDark = Color(0xFF17311B);

  static const Color warning = Color(0xFFB26A00);
  static const Color warningBgLight = Color(0xFFFFF4E0);
  static const Color warningBgDark = Color(0xFF3A290D);

  static const Color emergency = Color(0xFFC62828);
  static const Color emergencyBgLight = Color(0xFFFFEBEE);
  static const Color emergencyBgDark = Color(0xFF3E181A);

  static const Color offline = Color(0xFF526071);
  static const Color offlineBgLight = Color(0xFFECEFF3);
  static const Color offlineBgDark = Color(0xFF252E3B);

  static const Color bandOff = Color(0xFF6A4C93);
  static const Color bandOffBgLight = Color(0xFFF3EFF8);
  static const Color bandOffBgDark = Color(0xFF2C223B);
}
