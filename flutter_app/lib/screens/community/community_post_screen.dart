import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../core/language.dart';
import '../../core/ui.dart';
import '../../services/api_service.dart';
import '../../widgets/bento/bento_bar.dart';

class CommunityPostScreen extends StatefulWidget {
  const CommunityPostScreen({super.key, required this.post});

  final Map<String, dynamic> post;

  @override
  State<CommunityPostScreen> createState() => _CommunityPostScreenState();
}

class _CommunityPostScreenState extends State<CommunityPostScreen> {
  List<Map<String, dynamic>> _comments = const [];
  bool _loading = true;

  String get _postId => widget.post['id']?.toString() ?? '';

  Map<String, dynamic> _map(dynamic value) =>
      value is Map<String, dynamic>
          ? value
          : Map<String, dynamic>.from(value as Map);

  @override
  void initState() {
    super.initState();
    _loadComments();
  }

  Future<void> _loadComments() async {
    try {
      final rows = await ApiService.listCommunityComments(_postId);
      if (!mounted) return;
      setState(() => _comments = rows.map(_map).toList());
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _addComment() async {
    final controller = TextEditingController();
    try {
      final ok = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: Text(EkLanguage.text('Add comment', 'মন্তব্য যোগ করুন')),
          content: TextField(
            controller: controller,
            autofocus: true,
            minLines: 2,
            maxLines: 6,
            maxLength: 1000,
            decoration: InputDecoration(
              hintText: EkLanguage.text(
                'Keep the discussion useful and respectful.',
                'আলোচনাটি প্রয়োজনীয় ও সম্মানজনক রাখুন।',
              ),
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: Text(EkLanguage.text('Cancel', 'বাতিল')),
            ),
            FilledButton(
              onPressed: () {
                if (controller.text.trim().isNotEmpty) {
                  Navigator.pop(dialogContext, true);
                }
              },
              child: Text(EkLanguage.text('Comment', 'মন্তব্য')),
            ),
          ],
        ),
      );
      if (ok != true) return;
      await ApiService.createCommunityComment(
        postId: _postId,
        text: controller.text.trim(),
      );
      await _loadComments();
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      controller.dispose();
    }
  }

  Future<void> _deleteComment(Map<String, dynamic> comment) async {
    final ok = await confirmAction(
      context,
      title: EkLanguage.text('Delete comment?', 'মন্তব্য মুছবেন?'),
      message: EkLanguage.text(
        'This comment will be permanently removed.',
        'এই মন্তব্যটি স্থায়ীভাবে মুছে যাবে।',
      ),
      action: EkLanguage.text('Delete', 'মুছুন'),
    );
    if (!ok) return;
    try {
      await ApiService.deleteCommunityComment(
        postId: _postId,
        commentId: comment['id']?.toString() ?? '',
      );
      await _loadComments();
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  String _date(String raw) {
    final parsed = DateTime.tryParse(raw)?.toLocal();
    return parsed == null ? '' : DateFormat('dd MMM, h:mm a').format(parsed);
  }

  String _typeLabel(String type) {
    switch (type) {
      case 'discussion':
        return EkLanguage.text('Discussion', 'আলোচনা');
      case 'announcement':
        return EkLanguage.text('Announcement', 'ঘোষণা');
      default:
        return EkLanguage.text('Post', 'পোস্ট');
    }
  }

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<bool>(
      valueListenable: EkLanguage.bangla,
      builder: (context, _, _) => Scaffold(
        backgroundColor: BentoColors.scaffold(context),
        appBar: AppBar(
          backgroundColor: BentoColors.scaffold(context),
          elevation: 0,
          title: Text(EkLanguage.text('Discussion', 'আলোচনা')),
        ),
        floatingActionButton: FloatingActionButton.extended(
          onPressed: _addComment,
          icon: const Icon(Icons.add_comment_rounded),
          label: Text(EkLanguage.text('Comment', 'মন্তব্য')),
        ),
        body: RefreshIndicator(
          onRefresh: _loadComments,
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 110),
            children: [
              BentoCard(
                padding: const EdgeInsets.all(20),
                background: BentoColors.module(context, 'study').tint,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _typeLabel(widget.post['type']?.toString() ?? 'post'),
                      style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w800),
                    ),
                    const SizedBox(height: 10),
                    Text(
                      widget.post['title']?.toString() ?? '',
                      style: const TextStyle(fontSize: 21, fontWeight: FontWeight.w900),
                    ),
                    const SizedBox(height: 10),
                    Text(
                      widget.post['content']?.toString() ?? '',
                      style: const TextStyle(fontSize: 14, height: 1.5),
                    ),
                    const SizedBox(height: 14),
                    Text(
                      '${widget.post['authorName'] ?? 'Student'} · ${_date(widget.post['createdAtIso']?.toString() ?? '')}',
                      style: TextStyle(fontSize: 11, color: BentoColors.onTintMuted(context)),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 22),
              Text(
                EkLanguage.text('Comments', 'মন্তব্য'),
                style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w900),
              ),
              const SizedBox(height: 10),
              if (_loading)
                const Padding(
                  padding: EdgeInsets.all(28),
                  child: Center(child: CircularProgressIndicator()),
                )
              else if (_comments.isEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 28),
                  child: Text(
                    EkLanguage.text(
                      'No comments yet. Start the discussion.',
                      'এখনও কোনো মন্তব্য নেই। আলোচনা শুরু করুন।',
                    ),
                    textAlign: TextAlign.center,
                    style: TextStyle(color: BentoColors.onTintMuted(context)),
                  ),
                )
              else
                for (final comment in _comments) ...[
                  BentoCard(
                    padding: const EdgeInsets.all(16),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const CircleAvatar(
                          radius: 18,
                          child: Icon(Icons.person_rounded, size: 18),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                comment['authorName']?.toString() ?? 'Student',
                                style: const TextStyle(fontWeight: FontWeight.w800),
                              ),
                              const SizedBox(height: 3),
                              Text(
                                comment['text']?.toString() ?? '',
                                style: const TextStyle(height: 1.4),
                              ),
                              const SizedBox(height: 5),
                              Text(
                                _date(comment['createdAtIso']?.toString() ?? ''),
                                style: TextStyle(fontSize: 10, color: BentoColors.onTintMuted(context)),
                              ),
                            ],
                          ),
                        ),
                        if (comment['canDelete'] == true)
                          IconButton(
                            visualDensity: VisualDensity.compact,
                            tooltip: EkLanguage.text('Delete', 'মুছুন'),
                            onPressed: () => _deleteComment(comment),
                            icon: const Icon(Icons.delete_outline_rounded, size: 18),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 10),
                ],
            ],
          ),
        ),
      ),
    );
  }
}
